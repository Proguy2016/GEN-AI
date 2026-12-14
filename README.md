<img src="static/img/logo.png" alt="Interlock logo" width="96">

# Interlock

**Human-in-the-loop web testing.** Like a railway interlocking, which holds a train until
the signalman clears the route, nothing here runs until the tester approves it.

A web testing assistant where **the tester stays in charge**. It inspects a real webpage,
drafts test cases with a free-tier model, turns approved cases into Playwright tests
(Page Object Model), runs them in a visible browser, and repairs locators when the page
changes. Nothing runs, and nothing changes, until the tester approves it.

Built with **Python 3.13, FastAPI, Playwright, pytest, SQLite** and the **Google Gemini
free-tier REST API**.

- Phase 1 design: [docs/PHASE1_DESIGN.md](docs/PHASE1_DESIGN.md)
- Phase 2 design, resources and limitations: [docs/PHASE2_DESIGN.md](docs/PHASE2_DESIGN.md)

---

## The workflow (and its three approval gates)

```text
 1 Inspect page ──► 2 Design tests ──► [Gate 1: approve plan]
                                           │
                    3 Review code  ◄───────┘ (generated from the approved plan)
                           │
                    [Gate 2: approve code] ──► 4 Run (visible browser, screenshots)
                                                   │
                       feedback / failed run ──────┴──► back to 2 (revise plan)

 5 Maintain: rescan the changed page ──► compare ──► [Gate 3: approve repair] ──► rerun affected tests
 6 Versions: every plan and code version is kept; diff any two; restore an old one
 7 Usage:    tokens and response time for every model call, plus averages
```

---

## Project structure

```text
├── .env.example            # Config template (copy to .env; .env is never committed)
├── requirements.txt
├── pyproject.toml          # pytest settings and markers
├── prompts/                # Prompt templates, kept out of the code (Lab 8 style)
│   ├── page_analyst.txt    #   Phase 1 analysis of selected elements
│   ├── test_designer.txt   #   first draft of test cases
│   └── test_reviser.txt    #   revise cases from feedback, answers and run results
├── app/
│   ├── main.py             # FastAPI routes; the approval gates live here
│   ├── config.py           # Settings from .env (the API key never reaches the UI or runner)
│   ├── llm/                # Model layer (Lab 8): LLMConfig, LLMClient base, GeminiClient
│   ├── assistant.py        # Builds the prompts and asks the model for analysis / plans
│   ├── plans.py            # Test plan models + audit (grounded? requirements cited?)
│   ├── code_generator.py   # Approved plan -> page object + pytest-playwright tests
│   ├── code_validator.py   # Gate 2 checks: syntax, safety, observed + unique locators
│   ├── maintenance.py      # Compare two inspections, propose evidence-backed repairs
│   ├── versioning.py       # Version text and unified diffs
│   ├── runner_bridge.py    # Starts the isolated browser processes (shell=False, clean env)
│   ├── os_sandbox.py       # Windows folder labels for the runner sandbox (.env, storage locked)
│   ├── security.py         # URL allowlist, id checks, untrusted-data wrapper, clean env
│   ├── storage.py          # SQLite: inspections, model calls, suites, versions, runs
│   └── schemas.py          # Pydantic models shared by the API and storage
├── runner/
│   ├── inspect_worker.py   # Visible Chromium: extract elements, count locator matches
│   ├── pytest_worker.py    # Custom pytest runner (Lab 6 style) -> result.json
│   ├── sandbox_launcher.py # Puts each worker in the OS sandbox: low integrity + Job object
│   └── test_support/conftest.py  # Runner-owned: keeps the browser on the target, screenshots
├── demo_site/v1, v2        # Small local login page and its modified version (for the demo)
├── static/                 # Web UI: index.html, css/app.css, js/*.js (ES modules)
└── tests/                  # pytest suite (see "Running the tests")
```

---

## Setup

```powershell
pip install -r requirements.txt
```

```powershell
playwright install chromium
```

```powershell
Copy-Item .env.example .env
```

Edit `.env` and add your **free-tier** Google AI Studio key:

```ini
GEMINI_API_KEY=your_free_tier_key
LLM_MODEL=gemini-3.5-flash-lite
ALLOWED_HOSTS=webdriveruniversity.com,www.webdriveruniversity.com,127.0.0.1,localhost
TEST_TIMEOUT_SEC=180
TEST_SLOWMO_MS=300
```

`.env` is in `.gitignore`. The key is sent only in the `x-goog-api-key` header and is
removed from the environment of every browser process.

## Running

Terminal 1, the demo site (two versions of a login page):

```powershell
python -m http.server 8001 --bind 127.0.0.1 --directory demo_site
```

Terminal 2, the assistant:

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`.

---

## Phase 2 demo walkthrough

Demo credentials on the demo site: `tester` / `secret123`.

1. **Inspect.** Enter `http://127.0.0.1:8001/v1/index.html` and press *Inspect page*. A
   visible Chromium window opens, the elements and their checked locators appear, with
   highlight boxes on the screenshot.
2. **Design tests.** Open *Design tests*, give the suite a name and goal, and paste the
   requirements, one per line:
   ```text
   R1: Valid credentials show "Welcome, User!"
   R2: Wrong credentials show "Invalid credentials"
   R3: Submitting empty fields shows an alert asking to fill in both fields
   R4: Reset clears both fields
   ```
   The model drafts cases. Each step uses an observed element id, each case cites
   requirements, and each expected result is marked `requirement`, `tester`, `observed` or
   `assumption`. The audit lists problems (unknown element, non-unique locator, missing
   assertion). Answer the model's clarifying questions or edit cases by hand, then
   **approve the plan** (Gate 1).
3. **Review code.** *Generate code* writes a page object (`pages/…_page.py`) and tests
   (`tests/test_….py`). The validation panel shows syntax, safety and every locator checked
   against the inspection. Edit if needed, then **approve the code** (Gate 2).
4. **Run.** Choose cases and run. A visible, slowed-down browser runs the tests. Each result
   shows pass/fail, duration, the failure message and a screenshot.
5. **Feedback and rerun.** Press *Revise this case* on a result, describe what is wrong, and
   the plan is revised with the run evidence. Approve, regenerate, approve, and rerun.
6. **Rescan the modified site.** Open *Maintain* and rescan
   `http://127.0.0.1:8001/v2/index.html`. In v2 the login button was renamed (a clear
   change: the assistant proposes the repair with attribute-by-attribute evidence) and the
   Reset button appears twice (ambiguous: the assistant asks you to choose).
7. **Approve the repair** (Gate 3). Steps and expected results stay exactly the same; only
   element references change. Approve the regenerated code and rerun the affected tests.
8. **Versions.** Compare any two plan or code versions as a diff, and restore an old one
   (it comes back as a new, unapproved version).
9. **Usage.** Every model call with tokens (provider count or labelled estimate), model
   response time, browser time kept separate, and session / page averages.

---

## Running the tests

```powershell
python -m pytest
```

Runs every fast test: no model calls, no API key needed. The model is replaced with a
fake client and the browser runners with fakes (see `tests/conftest.py`).

| File | What it covers | Marker |
| --- | --- | --- |
| `tests/test_phase1_core.py` | URL allowlist, ids, clean runner env, untrusted-data wrapper, storage and averages, Gemini client (mocked HTTP), analysis cache | – |
| `tests/test_phase2_units.py` | requirement parsing, plan audit, code generation and validation, change detection and repair, diffs | `unit` |
| `tests/test_phase2_api.py` | the whole gated flow through the API | `api` |
| `tests/test_ui_escaping.py` | the web UI shows hostile page and model text as plain text | `ui` |
| `tests/test_integration_browser.py` | real inspection, real test run, rescan, repair, rerun on the demo site | `browser` (opt-in) |

```powershell
python -m pytest -m unit -v
```

```powershell
python -m pytest -m browser -v
```

---

## Submission deliverables

| Item | Where |
| --- | --- |
| Design document (architecture, gates, resources, security, limitations, changes since Phase 1) | `docs/Phase2_Design_Document.pdf` (source: `docs/PHASE2_DESIGN.md`) |
| End-to-end demonstration | `docs/Phase2_Demo.mp4` |
| Approved test cases | `samples/phase2/approved_test_plans/` |
| Generated Page Object Model code | `samples/phase2/generated_code/` |
| Run evidence (results, JUnit report, screenshots) | `samples/phase2/run_evidence/` |
| Maintenance report and both inspections | `samples/phase2/maintenance_report.json`, `samples/phase2/inspection_v*.json` |
| Version differences | `samples/phase2/version_diffs/` |
| Model usage log (tokens, model time, fresh/reused, averages) | `samples/phase2/model_usage_log.json` |
| Screenshots of every demo step | `samples/phase2/ui_screenshots/` |
