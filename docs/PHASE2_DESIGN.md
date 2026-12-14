# Interlock, Phase 2 Design: Collaborative Test Design, Execution and Maintenance

Interlock is the name of our human-in-the-loop web testing assistant. Like a railway
interlocking, which holds a train until the signalman clears the route, it runs nothing
until the tester approves it.

**Course:** Generative AI for Software Testing, Phase 2 (Week 13)
**Builds on:** [PHASE1_DESIGN.md](PHASE1_DESIGN.md) (inspection, grounding, isolation)
**Repository:** github.com/Proguy2016/GEN-AI

| Team member | Student ID |
| --- | --- |
| Youssef Ahmed Abdelmoneim | 1220211 |
| Mahmoud Mohamed Attia | 4230175 |
| Mohamed Reda | 1220142 |
| Ahmed Sameh Salah | 4230138 |

---

## 1. What Phase 2 adds

| Brief requirement | Where it lives |
| --- | --- |
| Grounded test cases the tester can edit, clarify and approve | `app/assistant.py`, `app/plans.py`, `prompts/test_designer.txt`, `prompts/test_reviser.txt`, *Design tests* stage |
| POM Playwright code, syntax and locator validation, code review | `app/code_generator.py`, `app/code_validator.py`, *Review code* stage |
| Isolated, visible execution with pass/fail, screenshots, failure details | `app/runner_bridge.py`, `runner/pytest_worker.py`, `runner/test_support/conftest.py`, *Run* stage |
| Feedback, revision and approved reruns | `POST /api/suites/{id}/plan/revise` (with run evidence), *Revise this case* button |
| Rescan and evidence-backed locator repair, clarification when ambiguous | `app/maintenance.py`, *Maintain* stage |
| Versioning with diffs and restore | `artifact_versions` table, `app/versioning.py`, *Versions* stage |
| Tokens and response time per call, session and page averages | `llm_calls` table, *Usage* stage |

---

## 2. Architecture

```mermaid
flowchart LR
    UI["Web UI<br/>static/js/*.js"] -->|REST| API["FastAPI<br/>app/main.py<br/>(approval gates)"]

    API --> AS["assistant.py<br/>prompts/*.txt"]
    AS --> LLM["llm/GeminiClient<br/>(free tier)"]

    API --> PL["plans.py<br/>audit"]
    API --> CG["code_generator.py<br/>(templates, no model)"]
    API --> CV["code_validator.py<br/>(ast)"]
    API --> MT["maintenance.py<br/>(compare, repair)"]
    API --> ST[("SQLite<br/>storage.py")]
    API --> RB["runner_bridge.py<br/>subprocess, shell=False,<br/>no API key in env"]

    RB --> IW["inspect_worker.py<br/>visible Chromium"]
    RB --> PW["pytest_worker.py<br/>pytest-playwright --headed"]
    PW --> CF["runner conftest.py<br/>target guard, screenshots"]
```

The FastAPI process never imports Playwright and never runs generated code itself. Every
browser session runs in a child process started with `shell=False`, a timeout, and an
environment with every secret removed (`security.build_sanitized_runner_env`).

### Storage (SQLite)

| Table | Holds |
| --- | --- |
| `inspections` | observed elements, locator candidates with live match counts, browser time |
| `llm_calls` | purpose (analysis, test_design, test_revision), tokens, model time, browser time, reuse flag |
| `suites` | name, goal, requirements text, baseline inspection |
| `artifact_versions` | every plan and code version: number, source, note, approval time |
| `test_runs` | per-test outcome, duration, failure message and details, screenshot name |
| `maintenance_reports` | element-by-element comparison of two inspections |

---

## 3. The three approval gates

```mermaid
stateDiagram-v2
    [*] --> Draft: model drafts plan
    Draft --> Draft: tester edits / answers questions (new version)
    Draft --> PlanApproved: Gate 1
    PlanApproved --> CodeDraft: generate code
    CodeDraft --> CodeDraft: tester edits code (new version, re-validated)
    CodeDraft --> CodeApproved: Gate 2
    CodeApproved --> Results: run (visible browser)
    Results --> Draft: feedback with run evidence
    CodeApproved --> Report: rescan changed page
    Report --> PlanApproved: Gate 3 (approved repair)
```

| Gate | The server refuses unless… |
| --- | --- |
| **1. Approve plan** | it is the latest version, the audit finds no errors, and every clarifying question is answered or the tester explicitly accepts it as open |
| **2. Approve code** | it is the latest version and the validator passes (syntax, safety, locators); the code is re-validated again just before each run |
| **3. Approve repair** | every ambiguous or removed element has a tester decision; the repaired plan has exactly the same steps, values and expected results (`intent_signature`) |

A run needs approved code. A restored version is a *new* version and goes through its gate
again. These rules are enforced in `app/main.py`, so they hold even if someone calls the
API without the UI (`tests/test_phase2_api.py` checks each one).

---

## 4. Design decisions

**Structured plans, not free code from the model.** The model returns JSON that must
validate against `TestPlan` (pydantic). Each step names an `element_id` from the
inspection, and each expected result says where it came from: `requirement`, `tester`,
`observed` or `assumption`. `audit_plan` then checks grounding: unknown elements,
actions on the wrong kind of element, non-unique locators, requirement ids the tester
never gave, cases with no assertion. Assumptions are shown as warnings so the tester
confirms or corrects them.

**Code from templates.** `code_generator.py` turns the approved plan into code
deterministically. This gives three properties that matter for testing:

1. Every locator in the code is one that the browser actually observed and counted.
2. The same plan always gives the same code, so code diffs only show real changes.
3. Code generation costs no model calls, which keeps us inside the free tier.

The output follows the Page Object Model: `pages/base_page.py` (opening the page,
dialog capture), one page class with a property per element and one method per action,
and `tests/test_<suite>.py` with one pytest-playwright test per case.

**Validation with `ast`.** The validator parses every file and walks the syntax tree. It
allows only `re`, `pytest`, `playwright.sync_api` and `pages.*` imports, and rejects
`eval`, `exec`, `open`, dunder attribute access, script injection (`evaluate`,
`add_init_script`, `set_content`), network features (`route`, `request`), and pytest
features that could replace the runner's own fixtures (`fixture`, `importorskip`, hooks,
a `conftest.py`). URL constants must point at an allowed host. Each
`page.get_by_…(...)` / `page.locator(...)` call is normalised and looked up in the
inspection: `verified` (one match), `not_unique`, or `not_observed`.

**Execution (Lab 6 custom-runner style).** `pytest_worker.py` calls `pytest.main()` with
`--headed --slowmo`, `-k` for the selected cases and `--junitxml`. It then turns the
JUnit report into `result.json`. The runner-owned `conftest.py` blocks page navigation
to any host outside `ALLOWED_HOSTS` (for the whole browser context, pop-ups included)
and saves a screenshot after every test, passed or failed.

**Feedback loop.** *Revise this case* carries the tester's words and the run id to the
revision prompt. The prompt gets the failing test's message, so the model can see why it
failed. It is told never to weaken an assertion only to make a test pass: a failure can
be a real bug.

**Maintenance.** After a rescan, `compare_inspections` looks at every element the plan
uses:

| Status | Rule |
| --- | --- |
| unchanged | the approved locator still matches exactly one element, and that element is a top match |
| changed | one candidate clearly leads (score ≥ 0.30 and ≥ 0.15 ahead of the next) and has a unique locator |
| ambiguous | several candidates score within 0.15 of each other, or the best has no unique locator |
| removed | nothing scores ≥ 0.30 |

The score weighs role, tag, id, name, label, text, placeholder, type, test id, href and
position (within 60 px). The UI shows the evidence as attribute changes (old → new). The
assistant never guesses an ambiguous element: the tester chooses. A repair only remaps
element ids, and the regenerated code keeps the old page-object names, so the code diff
shows only the locator that changed. The tests that used the changed elements are listed
and preselected for the rerun.

**Model layer (Lab 8 structure).** `LLMConfig`, an abstract `LLMClient.generate(messages)`
and one provider class, `GeminiClient`. Prompts live in `prompts/*.txt`. Page content
always goes inside `<observed_page_data>` with `<` and `>` escaped, and the system prompt
says that anything inside is data, never instructions.

---

## 5. Resources

**Model:** Google Gemini free tier, `LLM_MODEL` in `.env` (default
`gemini-3.5-flash-lite`). The exact `modelVersion` returned by the provider is stored
with every call.

**Rate limits.** Free-tier limits (requests per minute, tokens per minute, requests per
day) are set per Google Cloud project, can change without notice, and are listed for
each model in AI Studio's rate-limit page; preview models get tighter limits. When
Google answers HTTP 429 (rate limit) or 503 (model overloaded, which we met during the
demo recording), `GeminiClient` waits 2 s and then 4 s and tries again
(`RETRY_WAITS_SEC`); if it is still limited, the tester sees the error with a hint to
wait a minute. The model time recorded is that of the successful request only, never the
waiting. Reused answers (Phase 1 cache) and template-based code generation keep a full
demo to about ten requests.

**Model calls per workflow step:**

| Step | Model calls |
| --- | --- |
| Analyse selected elements (Phase 1) | 1, or 0 when the identical request is reused from cache |
| Draft test plan | 1 |
| Revise plan (feedback, answers, run evidence) | 1 per revision |
| Generate code, validate, run, rescan, repair, diff, restore | 0 |

**Measured on our demo run** (one fresh call each, from `llm_calls`):

| Purpose | Prompt tokens | Output tokens | Model time |
| --- | --- | --- | --- |
| analysis | 1,119 | 440 | 2.3 s |
| test_design | 2,040 | 806 | 2.8 s |
| test_revision | 2,801 | 949 | 3.0 s |

Browser time is recorded separately: inspection time per inspection, test execution time
per run. A full demo with feedback and one repair stays under about ten model calls.

**Machine:** Windows, Python 3.13, Chromium from Playwright. No GPU is needed.

---

## 6. Security summary

- The API key lives only in `.env`, travels only in a request header, and is stripped from
  every child process environment. Exports and the UI never include it.
- Target URLs must be `http(s)` and on `ALLOWED_HOSTS`; the server listens on `127.0.0.1`.
- Ids in URLs are checked against strict patterns (`suite_` + 12 hex characters, etc.);
  generated file paths and test names are checked again before anything is written.
- Webpage and model text is put on the page with `textContent` only, never `innerHTML`
  (`tests/test_ui_escaping.py` renders hostile text in every stage to prove it).
- Generated code runs only after Gate 2, only after re-validation, in its own run folder,
  with a timeout, one run at a time.

**Execution sandbox.** Every browser session (inspections, rescans and test runs) runs in a
child process that is put in a Windows OS sandbox before its first line of worker code
(`runner/sandbox_launcher.py`, folder labels in `app/os_sandbox.py`):

| Layer | What Windows enforces |
|---|---|
| Low integrity level | The process (and pytest, the generated tests, Playwright and every Chromium process it starts) can write only to its own run folder, which is labelled low. Every other folder on the machine is write-protected by default. |
| "No read up" labels | `.env` and every file under `storage/` (the database, earlier runs' evidence) are labelled so a low-integrity process cannot read, write or run them. When a run ends, its folder gets the same label, so later runs cannot read or change it. |
| Job object | At most 64 processes and 4 GB of memory; clipboard, desktop switching and system-wide settings are blocked; when the runner ends (normally, by crash or by timeout) Windows kills every process left in the job, so no browser is left running. |
| Fail closed | The launcher reads the integrity level back and writes `sandbox_status.json`. If the sandbox did not start, the worker does not run and the app rejects the run. |

This sits under the earlier layers: no shell, secret-free environment, timeout, host guard
in the browser, and the code validator. `tests/test_os_sandbox.py` proves it: a probe
running in the sandbox can write its own folder but cannot write outside it, read `.env`,
or read or change an earlier run, while the same probe without the sandbox can. A
process it starts is killed when it ends. `RUNNER_SANDBOX=0` switches the sandbox off
(debugging or non-Windows machines only); the UI's isolation text then says so.

---

## 7. Limitations

- **The sandbox is Windows-specific and limits writes more than reads.** Low integrity
  blocks writes everywhere except the run folder, and the labels block reads of our own
  secrets (`.env`, `storage/`). Other files of the same Windows user that are readable by
  that user are still readable by the runner, and the network is not restricted beyond the
  browser's host guard (the code validator separately blocks imports such as `socket`,
  `os` and `open`). A container or AppContainer would also hide those files; Docker is not
  available on the target machine, so we chose the Windows mechanism that runs everywhere.
- **Single page.** A suite targets one page and its elements. Multi-page journeys would
  need one page object per page and navigation steps between them.
- **Fixed action and assertion vocabulary.** Steps are fill, click, check, uncheck,
  select option, press Enter. Expected results are visibility, enabled state, text,
  value, page text, URL, title and dialog text. Things like drag and drop or file upload
  are not supported.
- **Similarity scores are heuristic.** The weights and thresholds were tuned on the demo
  page. A large redesign may show many elements as ambiguous; that is on purpose, since it
  asks the tester instead of guessing.
- **The model can still be wrong.** The audit catches ungrounded steps and missing
  assertions, but not a wrong business rule written as a confident `requirement`. That is
  why every plan needs human approval.
- **Free-tier limits.** Rate limits can pause the workflow, and the provider's token
  counts are used when given; otherwise the count is an estimate and labelled `estimated`.
- **Local, single user.** No login. The app is meant to run on the tester's own machine.

---

## 8. Changes since the Phase 1 design

| Phase 1 plan | What we built, and why |
| --- | --- |
| Rescan matching by a hashed *fingerprint* (form, DOM path, HTML snippet, label, hash), tried in a fixed order | A weighted score over the attributes the runner already stores (test id, id, name, label, placeholder, text, type, href, position). A hash only says "equal / not equal"; a per-attribute score gives the tester readable evidence (`old → new`) and a margin that decides between *changed* and *ambiguous*. |
| No retry on HTTP 429 | Retry with backoff (2 s, 4 s) on 429 and 503 only, tested with `monkeypatch` on `time.sleep`. |
| Escape `<` and `>` in page data before wrapping it | Done in `security.py`; page data cannot close `<observed_page_data>` early. |
| Move `.env` outside the project, or Docker | Not done. Instead, generated code cannot read files: the AST validator rejects `open`, `__import__`, `os`, `subprocess`, dunder access and every import outside `re`, `pytest`, `playwright.sync_api` and `pages.*`, and the child process never receives the key. Stated as a limitation in section 7. |
| `llm_client.py` as one module | Split into `app/llm/` (`LLMConfig`, abstract `LLMClient`, `GeminiClient`) following Lab 8, with prompts in `prompts/*.txt`. |
| Model writes test code | The model writes a structured *plan* (JSON); code is generated from templates. Every locator is then one the browser observed, the same plan gives the same code, and code generation costs no model calls. |

---

## 9. Submission contents

| Brief item | Where |
| --- | --- |
| Source code and setup instructions | `app/`, `runner/`, `static/`, `prompts/`, `README.md` (`pip install -r requirements.txt`, `playwright install chromium`, copy `.env.example` to `.env`, `uvicorn app.main:app`) |
| Model and resource configuration | `.env.example` (no secrets), section 5 of this document |
| Architecture and limitations | sections 2 to 8 of this document |
| Approved test cases | `samples/phase2/approved_test_plans/` (plan v2 tester edit, v3 model revision after feedback, v4 approved repair) |
| Generated code | `samples/phase2/generated_code/` (every approved code version, Page Object Model) |
| Run evidence | `samples/phase2/run_evidence/` (`result.json`, JUnit `report.xml` and a screenshot per test, for each run) |
| Maintenance evidence | `samples/phase2/maintenance_report.json`, `inspection_v1_original.json`, `inspection_v2_modified.json` |
| Version differences | `samples/phase2/version_diffs/` |
| Model usage log | `samples/phase2/model_usage_log.json` (per call: tokens and their source, model time, fresh or reused; session and page averages) |
| Demonstration | `Phase2_Demo.mp4` and `samples/phase2/ui_screenshots/` |
| Unit tests | `tests/`, run with `python -m pytest` (the real-browser end-to-end test: `python -m pytest -m browser`) |

The demonstration follows the brief's required sequence on the local practice site
(`demo_site/v1` and the modified `demo_site/v2`): inspect, draft and edit test cases,
approve the plan (Gate 1), review generated code, approve execution (Gate 2), run and
inspect results, give feedback, revise and rerun, rescan the modified site, see one
locator change and one ambiguous change, choose the match, approve the repair (Gate 3),
rerun the affected tests, compare versions, and restore an earlier version. The video
records the assistant's window; the test browser opens as a separate visible window, and
its end state is kept as the per-test screenshots in the run evidence.
