# Member 3: Code and Execution

**Interlock team guide, written to be read from scratch.**

You own the part where a plan becomes real, running code. Once the tester approves a test plan (Gate 1, Member 2), your code turns it into a Playwright + pytest project in the **Page Object Model** style, checks that code for syntax errors, dangerous calls and unproven locators, lets the tester read and edit it and approve it at **Gate 2**, and then runs it in a separate, locked-down process with a visible browser. It collects pass/fail, timing, a screenshot and failure details for every test, so the tester can give feedback and run it again.

How to read this guide:

- **Section 1** is a checklist of the lab ideas your part uses.
- **Section 2** explains each idea from zero, says which lab it came from and what we did in that lab, then shows where it appears in your code.
- **Section 3** draws the border around your part.
- **Section 4** is your code, printed exactly as it is in the repository, with line numbers, plus an example of what it generates.
- **Section 5** walks through that code, block by block, until every line has been explained.

<div class="eli5"><b>The one-sentence version.</b> Member 2 wrote the recipe and a human approved it. You turn the recipe into exact cooking instructions, a food inspector checks them, a human signs them off, and then you cook in a separate kitchen with the door locked, taking a photo of every dish.</div>

## 1. Which lab concepts this part uses

| # | Concept | Lab | Where it shows up in your code |
|---|---|---|---|
| 1 | pytest basics: test functions, `assert`, `-v`, `-k`, markers | Lab 3 | the generated tests, `pytest_worker.build_pytest_args` |
| 2 | Fixtures, `yield` set-up and teardown, `conftest.py` | Lab 3, Lab 4 | `runner/test_support/conftest.py` |
| 3 | pytest-playwright: the `page` fixture, `--headed`, `--slowmo`, `--browser` | Lab 3 | generated tests, worker arguments |
| 4 | Playwright actions and `expect` assertions | Lab 3 | generated page objects and tests |
| 5 | Browser dialogs (alerts) | Lab 3 (Login Portal negative test) | `BasePage.handle_dialog` |
| 6 | A custom test runner started from a script | Lab 6 BDD (`custom_runner.py`) | `pytest_worker.py` |
| 7 | Screenshots after a test, attached to the result | Lab 6 BDD (`after_scenario` hook) | `screenshot_after_test` fixture |
| 8 | Test reports in a machine-readable format (JUnit XML) | Lab 4 (reporting), Lab 6 BDD (Allure results) | `--junitxml`, `read_junit_report` |
| 9 | Running another program safely: `subprocess.run`, timeout, `sys.executable`, own folder | Lab 8 (`run_pytest_tests` tool) | `runner_bridge.run_isolated_tests` |
| 10 | Generated tests are checked before they are trusted | Lab 8 (agent-written tests), Lab 4 ("verify with tests, a diff review and linting") | `code_validator.py`, Gate 2 |
| 11 | Selecting which tests run | Lab 6 BDD (tags), Lab 3 (`-k`) | `RunRequest.case_ids`, `-k` |
| 12 | Page Object Model | the project brief (not a lab) | `code_generator.py` |
| 13 | REST routes and status codes (400, 404, 409, 502) | Lab 4 | `main.py` routes |

## 2. The concepts, explained

### 2.0 Python basics you will meet

The general basics (imports, type hints, functions, classes, decorators, f-strings, `try`/`except`, comprehensions, regex) are explained in Member 1's guide, section 2.0. Four more appear in your files:

- **Multi-line strings.** `'''...'''` or `"""..."""` hold text over several lines. `BASE_PAGE_SOURCE` is a whole Python file stored as one string.
- **`repr()` and `!r`.** `repr("O'Brien")` gives `"O'Brien"` *with* quotes, written so that Python can read it back as the same string. In an f-string, `{value!r}` does the same. We use it to put text into generated code safely: whatever the text contains, it becomes one correct string literal and can never turn into code.
- **The AST (abstract syntax tree).** `ast.parse(source)` reads Python code *without running it* and gives back a tree: "this is an import", "this is a function call to `open`". It is how a checker can inspect code safely.
- **`finally`.** In `try: ... finally: ...`, the `finally` part always runs, whether the `try` part succeeded or raised an error. We use it to always release the run lock.

### 2.1 pytest (Lab 3)

<div class="eli5"><b>Like I'm five.</b> pytest is a referee. You write little functions named <code>test_something</code> that say "this must be true" with <code>assert</code>. pytest runs every one and tells you which passed and which failed.</div>

**What the lab taught.** Lab 3's first part covered pytest commands: `pytest` runs all tests, `pytest file.py::test_name` runs one, `-k "expression"` runs tests whose names match, `-v` shows each test's result, `-x` stops at the first failure, `-m marker` runs a group of tests registered in `pyproject.toml`.

**How we use it.** Every approved test case becomes one `def test_...(page: Page):` function. The worker runs pytest with `-v` (one line per test in the log) and `-k "test_tc1_... or test_tc3_..."` when the tester picks only some cases to run.

### 2.2 Fixtures, `yield` and `conftest.py` (Lab 3, Lab 4)

**What the labs taught.** Lab 3: a *fixture* is reusable set-up. A test asks for it just by naming it as a parameter, and pytest injects it. Code *before* `yield` is set-up, code *after* `yield` is clean-up, and it runs automatically after the test. Fixtures can depend on other fixtures. Lab 4 put shared fixtures in `conftest.py`, a file pytest loads automatically for every test in its folder.

**How we use it.** `runner/test_support/conftest.py` is copied into every run folder. It has three fixtures:

- `browser_context_args` *overrides* pytest-playwright's own fixture of the same name, to set the window size to 1280 x 800 (the same as the inspection).
- `restrict_to_test_target` is `autouse=True`, so it applies to **every** test without being named. Before `yield`, it installs a guard that blocks page navigation to any other host.
- `screenshot_after_test` is also `autouse=True`. It does nothing before `yield`; after `yield` (once the test has finished, passed or failed) it saves a full-page screenshot.

### 2.3 pytest-playwright (Lab 3)

**What the lab taught.** Lab 3 installed `pytest-playwright`, which adds a `page` fixture (a ready browser tab per test) and command-line options: `--headed` (show the browser), `--slowmo 500` (slow down each action), `--browser chromium`, `--tracing on`.

**How we use it.** Our generated tests ask for `page: Page`, exactly like Lab 3's tests. The worker passes `--browser chromium`, `--headed` (the project brief asks for a visible browser) and `--slowmo` from the settings.

### 2.4 Playwright actions and `expect` (Lab 3)

**What the lab taught.** Lab 3's tests used `page.fill(selector, text)`, `page.click(selector)` and checked results with `assert "Error" in page.text_content("body")`. Playwright also has `expect(...)`, assertions that **wait and retry** until they pass or time out (auto-waiting), which avoids flaky failures when the page is still updating.

**How we use it.** Each action in a plan becomes a Playwright call on a locator: `.fill(value)`, `.click()`, `.check()`, `.uncheck()`, `.select_option(value)`, `.press("Enter")`. Each expected result becomes an `expect`: `to_be_visible()`, `to_contain_text(...)`, `to_have_value(...)`, `to_have_url(...)`, `to_have_title(...)`.

### 2.5 Browser dialogs (Lab 3)

**What the lab taught.** Lab 3's second Playwright requirement: log in with wrong details on the WebDriverUniversity Login Portal and check that an **alert** says "validation failed". Alerts are browser pop-ups that are not part of the page, so you must listen for them with `page.on("dialog", handler)`.

**How we use it.** `BasePage` registers `handle_dialog`, which records each dialog's message and accepts it (clicks OK). A `dialog_contains` expectation then calls `wait_for_dialog_text()`, which waits up to 5 seconds for a dialog and returns its text. The demo login page shows its result in an alert, so this matters.

### 2.6 A custom runner (Lab 6 BDD)

<div class="eli5"><b>Like I'm five.</b> Instead of shouting "go!" at the runners yourself, you build a starting machine: it clears the track, sets the rules, fires the gun, and writes the results on a board.</div>

**What the lab taught.** Lab 6 (BDD) built `custom_runner.py`: a Python script that cleans the report and screenshot folders, reads which tags to run (from Jenkins's `BEHAVE_TAGS` or the command line), and starts Behave from code with `behave_main(behave_args)`, passing arguments as a list (such as `--format allure_behave.formatter:AllureFormatter --outfile reports/allure-results`).

**How we use it.** `runner/pytest_worker.py` is our custom runner for pytest. It reads its settings (which tests, headed, slow-mo) as JSON on stdin, starts pytest from code with `pytest.main(args)`, where `args` is a list just like `behave_args`, then turns pytest's report into `result.json`. Like the Lab 6 runner, it prepares a clean folder first: `run_isolated_tests` creates a brand-new folder for every run.

### 2.7 Screenshots after every test (Lab 6 BDD)

**What the lab taught.** Lab 6 (BDD) used the Behave hook `after_scenario(context, scenario)` in `features/environment.py`: if the scenario failed, take `context.page.screenshot(...)` and attach it to the Allure report (even a placeholder image for API tests, to practise the attachment).

**How we use it.** Our `screenshot_after_test` fixture is the pytest version of that hook. We take a screenshot after **every** test, not only failures, because the brief asks for screenshots in the results, and seeing a passing screen is useful evidence too. If the screenshot itself fails (the page crashed), we print a note instead of raising, so the real test result is not hidden.

### 2.8 Reports: JUnit XML (Lab 4, Lab 6 BDD)

**What the labs taught.** Lab 4 compared reporting options: Allure, HTML and **JUnit XML**. Lab 6 had Behave write raw results (JSON files in `reports/allure-results`) that a separate tool turned into a report. The idea: the test tool writes structured results, and something else reads them.

**How we use it.** The worker runs pytest with `--junitxml report.xml`. JUnit XML is a standard format: one `<testcase>` element per test, with a `<failure>`, `<error>` or `<skipped>` child if it did not pass, and a `time` attribute. `read_junit_report` reads that XML with Python's `xml.etree.ElementTree` and turns it into a simple list: name, outcome, duration, failure message, details, screenshot file.

### 2.9 Running pytest in its own process (Lab 8)

**What the lab taught.** Lab 8's `run_pytest_tests` tool ran pytest with `subprocess.run([sys.executable, "-m", "pytest", ...], capture_output=True, text=True, timeout=...)`. We hit real problems: a bare `"python"` found the wrong Python (fixed with `sys.executable`), and pytest wandered off scanning `C:\` until we gave it `--rootdir`.

**How we use it.** `run_isolated_tests` uses the same pattern, with the same lessons applied:

- `sys.executable` for the right Python,
- `cwd=run_dir` plus a `pytest.ini` with `testpaths = tests`, which makes the run folder pytest's root, so pytest never looks anywhere else (the Lab 8 `--rootdir` lesson),
- `timeout` so a hanging test cannot hang the app,
- `shell=False` and a secret-free environment (from Member 1's `security.py`), so tests can never read the API key,
- every run in a **new** folder (`storage/test_runs/<run_id>/`), so runs never mix.

### 2.10 Never trust generated code blindly (Lab 8, Lab 4)

**What the labs taught.** In Lab 8 the agent *wrote* unit tests by itself, and we ran them to check them. Some runs went wrong: hallucinated tool calls, looping. Lab 4's "Debugging using AI" slides ended with: always verify with tests, a diff review and linting, never apply fixes blindly.

**How we use it.** `code_validator.py` is our linter and reviewer, and it runs before any code may be approved or run:

1. **Syntax.** Every file must parse with `ast.parse`.
2. **Safety.** Walk the syntax tree and reject dangerous things: imports other than `re`, `pytest`, `playwright.sync_api` and our own `pages`; calls such as `eval`, `exec`, `open`; Playwright features that run JavaScript, upload files, change routing or reach other hosts (`evaluate`, `route`, `set_input_files`, `context`...); pytest features that could replace our runner's fixtures (`fixture`, `usefixtures`, hooks named `pytest_...`); and any `http(s)://` URL outside the approved hosts.
3. **Locators.** Every locator in the code must be one Member 1 *observed*, and it must have matched exactly one element. Locators must be built straight from `page` (or `self.page`): a locator behind another name (`p = page; p.locator(...)`) or chained from another locator cannot be checked, so it is rejected.
4. **Structure.** Every test must check something, with `expect(...).to_...()` or a real `assert`, and no two tests may share a name. A test that checks nothing always passes, and two tests with one name mean Python silently keeps only the last.

This matters because the tester can **edit** the code during review. Gate 2 checks the edited code with the same rules.

### 2.11 Choosing which tests run (Lab 6 BDD, Lab 3)

**What the labs taught.** Lab 6 (BDD) used tags (`@smoke`, `@regression`) and `--tags=...` to run a subset, and made it a Jenkins choice parameter. Lab 3 used `pytest -k "expression"`.

**How we use it.** On the Run page the tester ticks which cases to run. `RunRequest.case_ids` carries them; `main.py` turns case IDs into test names; the bridge checks each name is a plain identifier; and the worker passes `-k "test_a or test_b"`. After a repair, Member 4's Rescan page uses the same route to rerun only the affected cases.

### 2.12 The Page Object Model (project brief)

<div class="eli5"><b>Like I'm five.</b> Instead of every recipe saying "the third drawer from the left, under the sink", you label the drawer "spoons" once. Every recipe just says "get a spoon". If the spoons move, you fix one label, not every recipe.</div>

This one is not from a lab; the project brief requires it. A **page object** is a class that represents one page. It holds the page's locators as named attributes (`self.username_input = page.get_by_role(...)`) and one method per action (`fill_username_input(value)`). Tests only call those methods. When a locator changes, only the page object changes, and the tests stay identical. Member 4's repairs rely on this: a repaired locator changes one line in `pages/`, and nothing in `tests/`.

Our layout is the normal pytest-playwright layout:

- `pages/base_page.py`: shared helpers (open the page, record dialogs).
- `pages/<page>_page.py`: one class with the locators and actions.
- `tests/test_<suite>.py`: one test function per approved case.

**Why templates, not the model?** The model already did the creative work (which cases, steps and expected results) and a human approved it. Turning the plan into code with fixed templates means every locator is *copied* from the inspection, so the code is grounded by construction, and the same plan always produces the same code. The model never writes code that runs on your machine.

### 2.13 REST routes and status codes (Lab 4)

**How we use it.** Your routes are listed in section 3. You use 400 (unknown case IDs), 404 (screenshot not found), **409 Conflict** (Gate 1 not passed, Gate 2 not passed, validation failed, another run in progress) and 502 (the test runner itself failed).

## 3. The scope of this part

**You own:**

- **Code generation** (`app/code_generator.py`): plan to Page Object Model code.
- **Code validation** (`app/code_validator.py`): syntax, safety, locator and structure checks.
- **Execution**: starting the run (`app/runner_bridge.py`, second half), the custom runner (`runner/pytest_worker.py`), and the runner's own `conftest.py`. The OS sandbox your runs go through is a separate part (`sandbox_os_isolation.pdf`), not yours.
- **The result shapes** in `schemas.py` (`TestResult`, `TestRunRecord`).
- **The routes** for generating, editing and approving code (Gate 2), running tests, and fetching run screenshots.

**You do not own:**

- The plan itself, or revising it after feedback (Member 2). The "Revise this case" button sends your run's results to Member 2's revise route.
- Inspection and the secret-free environment (Member 1).
- Storing versions and runs, diffs and restores (Member 4). Member 4's repair calls your `generate_code` with `keep_names` so a repair changes only the locator.

**Your routes:**

| Method and path | What it does | Codes |
|---|---|---|
| `POST /api/suites/{id}/code/generate` | generate code from the approved plan | 200, 409 (plan not approved) |
| `PUT /api/suites/{id}/code` | save the tester's edited code as a new version | 200, 409 |
| `POST /api/suites/{id}/code/approve` | **Gate 2** | 200, 409 |
| `POST /api/suites/{id}/runs` | run the approved tests (all, or chosen cases) | 200, 400, 409, 502 |
| `GET /api/suites/{id}/runs/{run_id}/screenshots/{name}` | one test's screenshot | 200, 404 |

**The journey of a run:**

1. The plan is approved (Gate 1). The tester clicks **Generate code**: `generate_code` renders the files and they are saved as a code version.
2. The tester reads the code and the locator checks, edits if needed (a new version), and approves it: **Gate 2** re-validates and refuses anything that fails.
3. The tester clicks **Run**. `run_tests` checks Gate 2 again, re-validates (in case anything changed), takes a lock so only one browser runs, and calls `run_isolated_tests`.
4. The bridge writes the files into a fresh folder, adds the runner's `conftest.py`, `pytest.ini` and allowed hosts, and starts `pytest_worker.py`.
5. The worker runs pytest with a visible browser. The fixtures guard the host and save screenshots, and pytest writes `report.xml`. The worker turns that into `result.json`.
6. `main.py` maps each test back to its case ID, decides the overall status, saves the run, and the UI shows pass/fail, time, screenshot and failure details per case. The tester can send a failure to Member 2's revise route and run again.

## 4. The code for this part

### 4.1 Code generation: `app/code_generator.py`

@@code app/code_generator.py@@

### 4.2 What it produces (an example)

This is real output of `generate_code` for the sample login page and two-case plan used in our unit tests (`tests/conftest.py`). It is not stored in the app; it is here so you can see the result of every template.

@@code docs/team/examples/example_page_object.py@@

@@code docs/team/examples/example_test_file.py@@

### 4.3 Code validation: `app/code_validator.py`

@@code app/code_validator.py@@

### 4.4 Starting a run: `app/runner_bridge.py` (lines 1-40 and 155-207)

@@code app/runner_bridge.py 1-40@@

@@code app/runner_bridge.py 155-207@@

### 4.5 The custom runner: `runner/pytest_worker.py`

@@code runner/pytest_worker.py@@

### 4.6 The runner's own pytest set-up: `runner/test_support/conftest.py`

@@code runner/test_support/conftest.py@@

### 4.7 Result shapes: `app/schemas.py` (lines 222-246)

@@code app/schemas.py 222-247@@

### 4.8 The routes: `app/main.py` (code review with Gate 2, execution)

@@code app/main.py 477-621@@

## 5. Explanation of the code

"L12" means line 12 of the file being discussed; "L12-18" means lines 12 to 18.

> **Lines that are not listed one by one.** Four kinds of line are explained here once instead of in every table: `from __future__ import annotations` (it only enables modern type hints, see section 2.0); comment banners such as `# ----` / `# 3. Collaborative test design` (they only divide a file into sections, and Python ignores comments); closing brackets and closing `"""` quotes (they end something the row above already explained); and short docstrings directly under a `def` (they describe the function in one sentence, which its row already says). Every other line is in a table below.

### 5.1 `app/code_generator.py`

<div class="eli5">This file is a printing press with fixed letter-blocks. Feed in an approved plan and an inspection, and it prints the same Python files every time, using only locators that were seen on the page.</div>

#### Set-up and the base page (L1-66)

| Lines | What they do |
|---|---|
| L1-13 | Docstring: why the code is made from templates and not by the model (2.12), and the three kinds of output file. |
| L17 | `keyword`: Python's list of reserved words (`class`, `if`...), so we never name an attribute `class`. |
| L18 | `re`, for regular expressions. |
| L20-21 | The plan models, `referenced_element_ids` (Member 2), and the inspection models (Member 1). |
| L23 | `BASE_PAGE_SOURCE`: the whole `pages/base_page.py` file as one string. It is the same for every suite. |
| L25 (in the string) | The generated file imports `Page` from Playwright. |
| L28-29 | `class BasePage` with an empty `URL`; each page class sets its own. |
| L31-35 | The constructor keeps the Playwright `page`, starts an empty list of dialog messages, and registers `handle_dialog` for every browser dialog (2.5). |
| L37-39 | `handle_dialog`: remember the dialog's text, then accept it (click OK) so the page can carry on. |
| L41-42 | `open()`: go to the page's URL. Every test starts with this. |
| L44-45 | `body()`: a locator for the whole page body, used by "page text contains" checks. |
| L47-53 | `wait_for_dialog_text`: check every 100 ms, for up to 5 seconds, whether a dialog has appeared; then return all dialog texts joined with ` \| `. Dialogs can appear a moment after a click, so we wait instead of checking once. |
| L56-66 | `ROLE_SUFFIX`: the word added to an attribute name for each role, so names read well: a textbox becomes `..._input`, a combobox `..._select`. |

#### Naming helpers (L69-145)

| Lines | What they do |
|---|---|
| L69-72 | `slugify(text, max_words=6)`: lower-case the text, keep only runs of letters and digits, take at most `max_words` of them, join with `_`. The docstring shows an example: `'Invalid login: shows alert!'` becomes `invalid_login_shows_alert`. Safe for Python names. |
| L75-78 | `single_line(text, limit=90)`: collapse all whitespace, including line breaks, into single spaces and cut to `limit`. Used for comments and docstrings in generated code. A line break inside a comment would end the comment, and the next line would be *code*, so removing line breaks closes that door. |
| L81-86 | `page_class_name`: the first 4 words of the page title, each capitalised, joined, plus `Page` (`Practice Portal \| Sign in` becomes `PracticePortalSignInPage`). No usable words: `Target`. A class name cannot start with a digit, so prefix `Page` if needed. |
| L89-91 | `page_module_name`: `CamelCase` to `snake_case` for the file name. The regex `(?<!^)(?=[A-Z])` matches the empty spot before every capital letter except at the very start, and `re.sub` puts `_` there. |
| L94-97 | `name_for_test(case)`: `test_` + the case ID (through Member 2's `case_id_slug`, so `TC-1` becomes `tc_1`) + the title, all slugified (`test_tc1_valid_login_shows_welcome`). Member 2's plan audit refuses two case IDs with the same slug, so two tests can never get the same name. Starting with the case ID lets results be mapped back to cases (`main.case_for_test`). `rstrip("_")` drops a trailing underscore; an empty name becomes `test_case`. |
| L100-107 | `element_attribute_names(elements, keep_names=None)`: a readable attribute name for each element (`username_input`). The docstring explains `keep_names`: a repair (Member 4) can keep the old names so the diff shows only the changed locator. |
| L108-109 | The result, and the names already used. |
| L110-115 | If a kept name was given for this element and is still free, use it and move on. |
| L116-117 | Otherwise build a name from the best text: label, placeholder, visible text, `name` attribute or id, slugified to 4 words, or the element ID if all are empty. |
| L118-119 | Add the role suffix, unless the name already ends with it (`reset_button` is not `reset_button_button`). For a role not in the table, the tag name is used. |
| L120-121 | A name that starts with a digit or is a Python keyword gets `el_` in front. |
| L122-127 | If the name is taken, try `name_2`, `name_3`... until it is free; then record it. |
| L128 | Return `{element_id: name}`. |
| L131-140 | `attribute_names_in_code(files)`: the reverse: read names back from existing code. Each locator line in a page object has a comment above it (`# el_001: <input> 'Username'`), so the regex finds `# el_NNN: ...` followed on the next line by `self.<name> = `. Member 4 uses this to keep names during a repair. |
| L143-145 | `method_name(action, attribute)`: `fill` + `username_input` makes `fill_username_input`. Two actions get friendlier prefixes: `select_option` becomes `select_...`, and `press_enter` becomes `press_enter_in_...`. |

#### Putting the files together (L148-173)

| Lines | What they do |
|---|---|
| L148-155 | `generate_code(plan, inspection, suite_name, plan_version, keep_names=None)` returns `{file path: source code}`. |
| L156 | ID-to-element map. |
| L157-158 | Only the elements the plan actually uses (that also exist), in a stable sorted order. Unused elements never appear in the code. |
| L159 | Their attribute names. |
| L161-162 | The page class name and its module (file) name. |
| L163-172 | The four files: an empty `pages/__init__.py` (makes `pages` a package), the base page, the page object, and the test file (named from the suite name, or `test_suite.py`). |
| L173 | Return them. |

#### The page object template (L176-227)

| Lines | What they do |
|---|---|
| L176-182 | `_render_page_object(...)`: builds the page object file as a list of lines. |
| L183-188 | The module docstring: which page (title, or URL if there is no title, made single-line and quoted with `!r`), which inspection it came from, and the promise that every locator was observed and unique. |
| L190-192 | Imports: `Page` and `BasePage`. |
| L195-196 | `class <Name>(BasePage):` and `URL = '<final url>'`, written with `!r` so it is always a valid string literal. |
| L198-199 | The constructor calls `BasePage`'s constructor (dialog handling). |
| L201-205 | For each element: a comment with its ID, tag and label, then `self.<name> = <recommended locator expression>`. The expression is copied *exactly* from the inspection: that is what "grounded by construction" means. |
| L207-213 | Collect each distinct (action, element) pair the plan uses, in order, so each method is written once. |
| L215-226 | One method per pair: `fill` and `select_option` take a `value`; `press_enter` presses Enter; `click`, `check` and `uncheck` call the method of the same name (`self.x.click()`). |
| L227 | Join the lines with newlines, ending with a newline. |

#### Expectations and the test file (L230-297)

| Lines | What they do |
|---|---|
| L230-231 | `_render_expectation(exp, page_var, attributes)`: one line of assertion code. `repr(exp.value)` makes the expected value a safe string literal. |
| L232 | The target element's attribute, or `MISSING_<id>` (which the validator then flags) if somehow absent. |
| L233-245 | A dictionary from expectation kind to its code template. Element checks use `expect(target)...`. `page_text_contains` checks the body. `url_contains` and `title_contains` use a regex made from the value with `re.escape`, so special characters such as `?` or `.` are matched literally. `dialog_contains` uses a plain `assert ... in ...` on `wait_for_dialog_text()`, with a readable message. |
| L246 | Pick the template for this kind. |
| L249-256 | `_render_tests(...)`: builds the test file. |
| L257-259 | Does any case check URL or title? Only then is `import re` needed. |
| L260 | The page object variable is named after the module (`practice_portal_sign_in_page`). |
| L261-267 | The module docstring: suite name and the plan version the code came from. |
| L268-270 | `import re` only when needed. |
| L271-275 | Import `Page` and `expect`, and the page class. |
| L277-283 | For each case: two blank lines (Python style), `def test_...(page: Page):`, a one-line docstring with the case ID, title and requirement IDs, then create the page object and `open()` it. |
| L284-292 | One line per step: call the method, passing the value (with `!r`) for `fill` and `select_option`. |
| L293-296 | A blank line, then for each expectation a comment with its *basis* and the assertion line. The basis comment lets a reviewer see which checks were assumptions. |
| L297 | Join and return. |

### 5.2 The example output (section 4.2)

Reading the example from top to bottom: the page object's comment lines (`# el_001: <input> 'Username'`) come from L204; the `self.username_input = page.get_by_role(...)` lines come from L205, copied from the inspection; the four methods come from L215-226. In the test file, the function names come from `name_for_test`, the `'TC1: ... (requirements: R1)'` line from L281, the steps from L284-292, and `expect(...).to_have_value('')` from the `value_equals` template. Note that `fill_username_input` is written once in the page object even though both tests use it.

### 5.3 `app/code_validator.py`

<div class="eli5">This file is the food inspector. It reads the instructions without cooking anything (the AST), and refuses any that use forbidden tools, mention other addresses, or point at a drawer nobody has seen.</div>

| Lines | What they do |
|---|---|
| L1-11 | Docstring: the four checks (syntax, safety, locators, structure); Gate 2 needs all four to pass. |
| L15-20 | Imports: `ast`, regex, `Literal`, `urlparse`, Pydantic. |
| L22 | The inspection model. |
| L24-25 | `FILE_PATH_RE`: allowed file names: `pages/<name>.py` (but not `pages/conftest.py`: `(?!conftest)` is a *negative lookahead*, "not followed by conftest") or `tests/test_<name>.py`. Lower-case letters, digits and `_` only, so no `..` or other folders. |
| L26 | `ALLOWED_IMPORTS`: the only modules a test may import. |
| L27-30 | `FORBIDDEN_NAMES`: built-in functions that could run text as code (`eval`, `exec`, `compile`, `__import__`), read files (`open`), poke at hidden internals (`getattr`, `globals`...), or wait for input. |
| L31-41 | `FORBIDDEN_ATTRIBUTES`: methods that are forbidden after a dot. Playwright ones that run JavaScript, change routing (which could undo our host guard), make raw requests, upload files, reach the context or browser, take screenshots elsewhere, or replace the page's content. pytest ones that could load other modules or replace the runner's fixtures (`fixture`, `usefixtures`, `main`...). |
| L42-45 | `LOCATOR_METHODS`: the method names that create locators; their calls get checked against the inspection. |
| L46 | `PAGE_LEVEL_LOCATORS`: `page.locator('body')` is allowed without being observed, because it means "the whole page" (used by `body()`). |
| L49-55 | `LocatorCheck`: the result for one locator in the code: where, which expression, and a status (`verified`, `not_unique`, `not_observed`, `page_level`), plus the element and count. |
| L58-64 | `ValidationReport`: `ok`, four lists of errors (syntax, safety, locator, structure), and every locator check (shown to the tester on the Review page). |
| L67-73 | `normalize_expression`: two pieces of code can mean the same thing but be written differently (`"Login"` vs `'Login'`, extra spaces). Parsing to an AST and printing it back (`ast.unparse`) writes both the same way, so they compare equal. If it cannot be parsed, it is just trimmed. |
| L76-84 | `build_locator_index(inspection)`: a dictionary from every observed candidate locator (normalised) to its element and match count. `setdefault` keeps the first entry if two elements share an expression. |
| L87-89 | `_host_allowed(url, allowed_hosts)`: is this URL's host in the allowed set? |
| L92-94 | `_check_safety(path, tree, allowed_hosts)`: walk *every* node of the syntax tree. |
| L95-96 | Where the node is, for the message (`tests/test_x.py:12`). `getattr(node, "lineno", 0)` reads the line number if the node has one. This is the validator's own code, so it may use `getattr`. |
| L97-100 | `import x`: refuse anything not allowed. |
| L101-107 | `from x import y`: the module must be allowed or be our `pages` package; relative imports (`from . import ...`, `node.level` above 0) are refused; and forbidden names, or `*` (import everything), are refused. |
| L108-109 | A function named `pytest_...` is a pytest *hook* that could change how pytest runs; refused. |
| L110-111 | A forbidden built-in name anywhere (as a call, or even as a value): refused. |
| L112-116 | Any `.__something` attribute (a door into Python's internals) is refused, except `__init__` for `super().__init__`; any forbidden attribute is refused. |
| L117-118 | `global` and `nonlocal` statements are refused (no reason for a test to change outside variables). |
| L119-121 | Any text constant that starts with `http://` or `https://` must point at an allowed host. A test cannot quietly visit another site. |
| L122 | Return the errors. |
| L125-131 | `_locator_calls(tree)`: find every locator call in the code. It is a *generator* (it `yield`s results one at a time). The docstring explains the second kind of result: a locator built from anything else yields `None`. |
| L132-136 | Look only at calls of the form `<something>.<locator method>(...)`. |
| L137-142 | Is the `<something>` exactly `page` or `self.page`? |
| L143-148 | If so: rebuild the call as `page.<method>(...)` (so `self.page.locator(x)` and `page.locator(x)` compare the same), print it in normal form with `ast.unparse`, and yield the line number and expression. |
| L149-150 | If not, yield `None` for the expression. This closes a gap an audit found: `p = page` followed by `p.locator("#anything")` used to be skipped entirely, so the locator was never checked. The same goes for a locator chained from another locator (`page.locator("form").locator("#x")`), whose owner is a call, not `page`. |
| L153-155 | `_is_assertion(node)`: does this piece of code check something? |
| L156-157 | An `assert` statement counts, unless what it checks is a constant: `assert True` checks nothing. The generator uses `assert` for alert dialogs (`dialog_contains`). |
| L158-163 | Otherwise it must be a call of the form `expect(...).to_...(...)` or `expect(...).not_to_...(...)`. A bare `expect(page)` without a `.to_...` check does not count, because it checks nothing. |
| L166-168 | `_check_tests(path, tree, seen_names)`: the structure check, starting an empty error list. `seen_names` is shared across all test files, so a clash between two files is caught too. |
| L169-171 | Walk every function whose name starts with `test`, including methods inside a class (pytest runs those too). |
| L172-177 | Two tests with the same name: in one file Python keeps only the last one, so a test would silently disappear. Report it; otherwise remember where this name was first seen. |
| L178-180 | A test with no check at all (`_is_assertion` finds nothing anywhere in its body) would always pass. Report it. |
| L181 | Return the errors. |
| L184-187 | `validate_code(files, inspection, allowed_hosts)`: start a failing report, build the index, and allow the given hosts plus the inspected page's own host. |
| L188 | An empty dictionary of test names seen so far, for the structure check. |
| L190-191 | There must be at least one test file. |
| L193-196 | For each file, in a stable order: its path must be allowed (`pages/__init__.py` is a special case). A bad name is a safety error, and the file is not examined further. |
| L197-201 | **Syntax check**: parse the file; a `SyntaxError` is recorded with its line and message. |
| L203 | **Safety check**. |
| L204-205 | **Structure check**, for test files only (page objects have no tests). |
| L207-213 | **Locator check**. A locator built from something other than `page` (`None`) is an error straight away. |
| L214-218 | `page.locator('body')` is recorded as page-level and accepted. |
| L219-224 | Not found in the index: `not_observed`, an error. |
| L225-231 | Found: `verified` if it matched exactly one element, otherwise `not_unique` and an error. |
| L232-235 | Record the check either way, so the UI can show every locator with its status. |
| L237-239 | `ok` is true only if all four error lists are empty. Return the report. |

### 5.4 `app/runner_bridge.py`, lines 1-40 and 155-207

Lines 1-40 (the imports, `WORKER_SCRIPT` and `RunnerExecutionError`) are explained in Member 1's guide, section 5.4. Lines 43-91 (`_run_worker` and `read_sandbox_status`, which start every worker inside the Windows OS sandbox) are a separate part with its own guide, `sandbox_os_isolation.pdf`. Your lines:

| Lines | What they do |
|---|---|
| L31 | `TEST_WORKER_SCRIPT`: the path of `runner/pytest_worker.py`. |
| L34 | `RUNNER_CONFTEST`: the path of the runner's own `conftest.py`. |
| L35 | `TEST_NAME_RE`: a valid test name is `test_` + 1-120 lower-case letters, digits or `_`. |
| L36 | `GENERATED_FILE_RE`: the same file-name rule as the validator (5.3, L22). |
| L155-165 | `run_isolated_tests(run_id, files, selected_tests, allowed_hosts, settings)`: write the approved code into a fresh folder, run pytest, return the worker's results. |
| L166-169 | The run folder `storage/test_runs/<run_id>/`. If it already exists, stop: a run must never write over another. |
| L171-177 | Write each generated file. The file-name rule is checked **again** here (defence in depth: even if something slipped past the validator, nothing is written outside `pages/` and `tests/`). `target.parent.mkdir(...)` creates `pages/` and `tests/` as needed. |
| L178 | Make sure `pages/__init__.py` exists, so `from pages... import ...` works. `touch()` creates an empty file. |
| L180-182 | Copy the runner's own `conftest.py` in. Generated code is not allowed to have one (5.3, L22), so this is the only one. |
| L183 | Write `pytest.ini` with `testpaths = tests`. Its presence makes this folder pytest's root, so pytest looks nowhere else (2.9). |
| L184-186 | Write `runner_config.json` with the allowed hosts, which the conftest reads for its guard. |
| L188-190 | Check every selected test name against the pattern before it goes into a `-k` expression. |
| L191-195 | The job note for the worker: which tests, a visible browser (the brief asks for it), and the slow-mo setting. |
| L197-198 | Hand the worker, the note, the run folder and the time limit to `_run_worker` (the sandbox part). It starts the worker the Lab 8 way: `sys.executable`, JSON on stdin, `cwd` set to the run folder, the secret-free environment, captured output, UTF-8, no shell, a time limit. A timeout raises `RunnerExecutionError` with a clear message. Because of the sandbox, the tests can write only inside this run folder. |
| L200-203 | The worker always writes `result.json` when it finishes. If it is missing, the worker crashed before that, so report the last 1,500 characters of its output. |
| L204-205 | Read the result and attach the last 6,000 characters of pytest's log (shown under "Runner output" in the UI). |
| L206-207 | Attach what the sandbox reported for this run (`sandbox_status.json`: on, low integrity, the job limits), and return the result. |

### 5.5 `runner/pytest_worker.py`

<div class="eli5">This is the starting machine (Lab 6's custom runner): it reads its orders, fires the starting gun for pytest, and copies the scoreboard into a simple results file.</div>

| Lines | What they do |
|---|---|
| L1-10 | Docstring: what it is (Lab 6's custom runner idea), how it is started, its input and output, and that it imports nothing from `app/`. |
| L14-19 | Imports: `json`, regex, `sys`, `time`, `xml.etree.ElementTree` (reads XML; imported as `ET`), `Path`. |
| L21 | `pytest`, so we can call `pytest.main` from code. |
| L24-31 | `build_pytest_args(config)`: the argument list. `tests` (where the tests are), `--browser chromium`, `--junitxml report.xml` (2.8), `-p no:cacheprovider` (do not write a `.pytest_cache` folder), `-v`. |
| L32-33 | Add `--headed` unless the config says otherwise. |
| L34-35 | Add `--slowmo <ms>` if it is above 0. |
| L36-39 | If tests were selected, add `-k "test_a or test_b"`. The comment notes the names were already checked by the bridge. |
| L40 | Return the list. |
| L43-44 | `read_junit_report(path, run_dir)`: turn the XML into a list of dictionaries. |
| L45-47 | No report file: an empty list. |
| L48 | Parse the XML and go through every `<testcase>` element. |
| L49 | Assume passed until we find otherwise. |
| L50-56 | Look for a `<failure>`, `<error>` or `<skipped>` child. If found, set the outcome, take its `message` attribute and the last 4,000 characters of its text (the traceback), and stop looking. |
| L57 | The test's name, such as `test_tc1_login[chromium]` (pytest-playwright adds the browser in brackets). |
| L58-59 | The screenshot file name follows the same rule as the conftest (every run of characters that is not a letter, digit or `_` becomes `_`), so we can find it. |
| L60-67 | One result: the name without the `[chromium]` part, the outcome, the duration (the XML stores seconds; we want milliseconds), the message (capped at 1,000 characters), the details, and the screenshot's file name if the file exists. |
| L68 | Return the results. |
| L71-73 | `main()`: read the job note from stdin (`or "{}"` allows empty input); the run folder is the current directory. |
| L75-77 | Time the whole pytest run and run it from code with our arguments. `pytest.main` returns pytest's exit code. |
| L79-84 | The result: pytest's exit code, the test duration (browser time, kept apart from model time), and the parsed results. |
| L85 | Write it to `result.json`. |
| L86 | Always exit 0: the outcome is in the file, and the bridge treats a missing file as the real failure. |
| L89-90 | Run `main()` when started as a program. |

### 5.6 `runner/test_support/conftest.py`

| Lines | What they do |
|---|---|
| L1-10 | Docstring: written by the assistant, never by the model or tester; the validator stops generated code replacing it; its two jobs. |
| L12-17 | Imports, including `pytest` for the fixture decorator. |
| L19 | `RUN_DIR`: the folder this file is in (the run folder). |
| L20 | Read `runner_config.json`, written by the bridge. |
| L21 | The allowed hosts, lower-cased, as a set. |
| L22 | Where screenshots go. |
| L25-28 | Override pytest-playwright's `browser_context_args` fixture. It receives the original settings (a fixture depending on a fixture, Lab 3) and returns a copy (`{**dict, ...}` copies and adds) with a 1280 x 800 viewport. |
| L31-32 | `restrict_to_test_target(context)`: `autouse=True` applies it to every test. It uses pytest-playwright's `context` fixture, so it guards the whole browser context, including pop-up windows. |
| L35-45 | The guard, the same idea as the inspector's (Member 1's guide, 5.5 L395-408): block schemes other than http/https/data/blob; for a top-level page navigation (`parent_frame is None` means it is not inside a frame), block any host not allowed; otherwise continue. |
| L47-48 | Install the guard for every URL, then `yield`: the test runs now. |
| L51-53 | `screenshot_after_test(request, page)`: `autouse`, so it wraps every test. `request` is pytest's object describing the current test. `yield` first, so everything after it runs **after** the test, like Lab 6's `after_scenario`. |
| L54 | Create the screenshot folder if needed. |
| L55 | A safe file name from the test's name. |
| L56-59 | Take a full-page screenshot. If that fails (the page crashed), print a message instead of raising, so the test's own result is not replaced by a screenshot error. |

### 5.7 `app/schemas.py`, lines 222-247

| Lines | What they do |
|---|---|
| L222-231 | `TestResult`: one test's result. The test name and its case ID, the outcome (only the four allowed words), the duration, the failure message and details, and the screenshot's file name. `__test__ = False` stops pytest collecting this class. |
| L234-247 | `TestRunRecord`: one run. Its ID and suite, which code version and plan version ran (so a run always points at exactly what was executed), which cases were selected, the overall status (`passed`, `failed`, `error`, or `incomplete` when something was skipped; the comment on L242 explains it), the test duration (browser time, kept separate from model time as the brief asks), when, the results, and pytest's log. |

### 5.8 `app/main.py`, lines 477-621

| Lines | What they do |
|---|---|
| L481-483 | `EditCodeRequest`: the edited files (`{path: source}`) and an optional note. |
| L486-489 | `save_code_version(suite, plan_version, source, note, keep_names=None)`: generate code for a plan version and store it. |
| L490-491 | Load the inspection the plan was built on, and generate the files from that exact plan version. |
| L492-495 | Save them as a new version of kind `"code"`, as JSON `{"files": ...}`, with its source and note. `based_on=plan_version.number` records which plan the code implements. |
| L498-505 | `POST .../code/generate`: the latest plan must exist **and be approved** (Gate 1), otherwise **409**. Generate, save as source `generated`, return the suite state. |
| L508-519 | `PUT .../code`: the tester's edits during review. No code yet is **409**. Save as a new version, source `tester-edit`, still based on the same plan, and *unapproved*. |
| L522-524 | `validate_version(version)`: run the validator on a stored version, against its own inspection and the allowed test hosts. `code_files` (Member 4) reads the files out of the version. |
| L527-529 | `POST .../code/approve`: **Gate 2**. |
| L530-533 | Only the latest code version may be approved (**409** otherwise). |
| L534-536 | Re-validate on the server; any syntax, safety or locator error means **409**, even if the UI hid the button. |
| L537-538 | Mark it approved and return the state. |
| L545-546 | `RunRequest`: which case IDs to run; empty means all. |
| L549-558 | `case_for_test(test_name, plan)`: find the case a test belongs to. First pass: the exact generated name. Second pass, for a test the tester renamed: its `test_<case id>_` prefix. Exact names go first because prefixes can overlap: `test_tc_1_...` starts with `test_tc_`, the prefix of a case called `TC`. |
| L561-564 | `POST .../runs`: run the tests. |
| L565-567 | The latest code must be approved (**Gate 2**), otherwise **409**. |
| L568-570 | Validate **again** right before running. It is cheap, and it catches anything that changed since approval (for example a newer inspection). |
| L572-573 | Load the exact plan version this code was generated from. |
| L574-578 | Every requested case ID must exist (**400** otherwise). Turn the selected case IDs into test names. |
| L580-581 | Load the inspection; make a new run ID. |
| L582-583 | Take the run lock without waiting. If another run holds it, **409**: only one visible browser at a time. |
| L584-590 | Run the tests in isolation. A runner failure becomes **502**. `finally` releases the lock whether the run worked or not. |
| L592 | Turn each raw result into a `TestResult`, adding its case ID. `**item` passes every key of the dictionary as a named argument. |
| L593-601 | The overall status: `error` if there were no results at all; `failed` if any test failed or errored; `passed` only if **every** test passed; otherwise `incomplete`. A skipped test checked nothing, so a run with one cannot count as a pass, even when every test was skipped. |
| L602-607 | Build the run record: what ran, against which versions, which cases (all if none were picked), the status, the time, the results and the log. |
| L608-609 | Save it (Member 4) and return the suite state. |
| L612-621 | `GET .../runs/{run_id}/screenshots/{name}`: check the suite, the run ID, that the run belongs to this suite, and that the file name matches `SCREENSHOT_NAME_RE` (letters, digits and `_`, ending `.png`, so no `../`). Build the path inside the run's own folder, return **404** if missing, otherwise send the PNG. |

### 5.9 Questions you should be able to answer

1. **Why generate code with templates instead of the model?** The creative choices were already approved in the plan. Templates copy locators straight from the inspection, so the code is grounded by construction and repeatable, and no model-written code ever runs.
2. **What is the Page Object Model, and why use it?** Locators and actions live in one page class; tests only call its methods. A changed locator means one changed line, and the tests stay identical.
3. **What does the validator check?** Syntax (`ast.parse`), safety (imports, dangerous calls, Playwright and pytest features, other hosts), locators (built from `page`, observed, and unique) and structure (every test checks something, no duplicate names).
4. **Why validate again just before running?** Approval and execution happen at different times. Re-checking right before execution makes sure the code that runs is still valid.
5. **How is a test kept on the approved site?** The runner's `conftest.py` guards every page navigation in the browser context, and the validator rejects URLs to other hosts in the code.
6. **How do results map back to test cases?** Test names start with the case ID (`test_tc1_...`), so `case_for_test` can match each JUnit result to its case.
7. **Why a screenshot after every test, not just failures?** The brief asks for screenshots in the results, and a passing screen is useful evidence too. The fixture never hides the real result if a screenshot fails.
8. **Why is a run with a skipped test "incomplete", not "passed"?** A skipped test checked nothing. Calling the run a pass would claim an approved case was verified when it never ran.
