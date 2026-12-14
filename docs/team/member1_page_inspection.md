# Member 1: Page Inspection

**Interlock team guide, written to be read from scratch.**

You own the first stop on the line: a tester types a web address, and your code opens that page in a real browser, finds every button, link and text box on it, works out how a test could find each one again, takes a picture of the page, and hands all of that back as clean data. Everything the other three members do is built on top of what you collect. If you get the page wrong, every test case, every line of generated code and every repair after it is wrong too.

How to read this guide:

- **Section 1** is a checklist of the lab ideas your part uses.
- **Section 2** explains each idea from zero, says which lab it came from and what we did in that lab, then shows where it appears in your code.
- **Section 3** draws the border around your part: what is yours and what is not.
- **Section 4** is your code, printed exactly as it is in the repository, with line numbers.
- **Section 5** walks through that code, block by block, until every line has been explained.

<div class="eli5"><b>The one-sentence version.</b> Imagine you are blindfolded and someone hands you a TV remote. Before you can teach anyone to use it, you have to feel every button, say what it is ("the red one, top left, it says Power") and describe how to find it again. Member 1's code does that for a web page.</div>

## 1. Which lab concepts this part uses

| # | Concept | Lab | Where it shows up in your code |
|---|---|---|---|
| 1 | Playwright: launching a browser, headed vs headless, `slow_mo` | Lab 3 (Pytest, Playwright, LLM Interfaces) | `inspect_worker.py` lines 388-393 |
| 2 | Locators: finding an element on a page (CSS selectors, role, label, text) | Lab 3, Lab 8 (browser tools) | `inspect_worker.py` lines 262-370 |
| 3 | Auto-waiting and waiting for the page to be ready | Lab 3 | `inspect_worker.py` lines 229-250, 413-414 |
| 4 | Screenshots of the page | Lab 6 BDD (screenshot on failure), Lab 8 (`screenshot` tool) | `inspect_worker.py` lines 458-461 |
| 5 | Running JavaScript inside the page to read it (`page.evaluate`) | Lab 8 (`get_page_content` tool) | `inspect_worker.py` lines 26-214, 416-423 |
| 6 | Keeping secrets in `.env`, never in code; least privilege | Lab 3 ("How to deal with keys") | `config.py`, `security.py` lines 15-91 |
| 7 | Configuration through environment variables | Lab 6 BDD (Jenkins `BEHAVE_TAGS`), Lab 4 (Postman environments) | `config.py` lines 66-88 |
| 8 | Anatomy of a URL: scheme, host, path, query | Lab 4 (API Testing) | `security.py` lines 45-65, `inspect_worker.py` 253-259, 395-408 |
| 9 | REST APIs: GET and POST, JSON bodies, status codes 400/404/502 | Lab 4 | `main.py` lines 157-211 |
| 10 | Data validation with Pydantic models and `Field(...)` | Lab 8 (`LLMConfig`) | `schemas.py` lines 13-97 |
| 11 | Running another program with `subprocess.run` (capture output, timeout, `sys.executable`) | Lab 8 (`run_python_file` tool), Lab 6 BDD (custom runner) | `runner_bridge.py` lines 94-152 |
| 12 | Grounding, and checking the model only cites things that exist | Lab 6 RAG (citation audit) | `security.py` lines 94-166 |
| 13 | Unit tests vs integration tests | Lab 3 | how your part is tested (section 3) |

## 2. The concepts, explained

### 2.0 Python and JavaScript basics you will meet

These are not from one lab; every lab used them. If you already know them, skip ahead.

- **Module and import.** A `.py` file is a *module*. `import json` borrows Python's built-in JSON tools. `from pathlib import Path` borrows one thing (`Path`) from a module.
- **`from __future__ import annotations`.** Lets us write type hints like `str | None` everywhere without Python complaining on older versions. It changes nothing at run time.
- **Type hints.** `def validate_target_url(raw_url: str) -> str:` means "this takes text and gives back text". Python does not enforce hints; they are notes for people and tools.
- **Function.** `def name(arguments):` defines a reusable recipe. `return` hands back the result.
- **Class.** A blueprint for objects that carry data together. `class Settings:` describes what every settings object holds.
- **Decorator.** A line starting with `@` above a function or class, such as `@dataclass` or `@app.get("/")`. It wraps the thing below it and adds behaviour: `@dataclass` writes the boring `__init__` for you; `@app.get` registers a web route.
- **f-string.** `f"Host '{hostname}' is not allowed"` puts the value of `hostname` inside the text.
- **`try` / `except`.** "Try this; if it blows up with this kind of error, do that instead." `raise` throws an error on purpose.
- **`with` block.** Opens something and promises to close it afterwards, even on errors (`with path.open("rb") as fh:`).
- **List comprehension.** `[h.lower() for h in hosts]` means "make a new list with every host lower-cased".
- **Regular expression (regex).** A tiny pattern language for text. `^[a-z]+_[a-f0-9]{12}$` means "letters, an underscore, then exactly 12 hex digits, nothing else". The `^` and `$` pin it to the start and end.
- **JavaScript arrow function.** `(el) => el.id` is JavaScript for "a function that takes `el` and returns `el.id`". The page-reading script is JavaScript because it runs *inside the browser*.
- **DOM.** The Document Object Model: the browser's live tree of everything on the page. Every button and box is a *node* in that tree.

### 2.1 Playwright and the browser (Lab 3)

<div class="eli5"><b>Like I'm five.</b> Playwright is a robot that sits at a computer and uses a web browser for you: it opens pages, clicks, types and looks, and it never gets bored.</div>

**What the lab taught.** Lab 3's second part introduced Playwright, Microsoft's end-to-end testing tool. It automates Chromium, Firefox and WebKit, waits for elements on its own ("auto-waiting, no need for sleep"), and runs *headless* (invisible) or *headed* (a window you can watch). The demo command was `pytest test_saucedemo.py --headed --slowmo 500`: `--headed` shows the window and `--slowmo 500` slows each action by half a second so a person can follow it.

**What we did in that lab.** We wrote `test1.py`-`test3.py`. For example `test2.py` opened the WebDriverUniversity Contact Us page with `sync_playwright()`, launched `p.chromium.launch(headless=False)`, filled fields with `page.fill("input[name='first_name']", "Test")`, clicked submit and checked the page text. The two lab requirements were a navigation test (click CONTACT US, check the title) and a negative login test that captured an alert.

**How we use it.** `inspect_worker.py` uses exactly the same building blocks: `sync_playwright()`, `p.chromium.launch(headless=False, slow_mo=...)`, `browser.new_context(...)`, `context.new_page()`, `page.goto(url)`. The window is visible on purpose: the project brief asks that the tester can watch the browser, and `slow_mo` comes from the same idea as Lab 3's `--slowmo`.

New pieces you will see that the lab did not cover:

- A **browser context** is like a fresh private-browsing window: its own cookies and settings. We set its viewport (window size) to 1280 x 800 and `device_scale_factor=1` so one CSS pixel equals one screenshot pixel. That matters for drawing boxes on the screenshot later.
- **Routing** (`context.route("**/*", handler)`) lets our code see every network request before it leaves the browser and decide to let it continue or block it.

### 2.2 Locators (Lab 3 and Lab 8)

<div class="eli5"><b>Like I'm five.</b> A locator is directions to one thing on the page. "The third chair in the second row" works until someone moves the chairs. "The chair with your name on it" keeps working. Good locators are the name-tag kind.</div>

**What the labs taught.** In Lab 3 we found elements with **CSS selectors** such as `input[name='first_name']` and `input[type='submit']`. In Lab 8 the browser tools (`click_element`, `fill_input`) took a selector string too. Playwright also offers *semantic* locators that describe an element the way a person would: `get_by_role("button", name="Log in")`, `get_by_label("Username")`, `get_by_placeholder(...)`, `get_by_text(...)`, `get_by_test_id(...)`.

**How we use it.** For each element we build up to eight candidate locators, from the most robust to the most fragile, and we *test every one on the live page* with `.count()`:

1. `get_by_test_id` (a `data-testid` attribute the developers added for testers; changes least),
2. `get_by_role` with the accessible name (what a screen reader would say),
3. `get_by_label` (the label text of a form field),
4. `get_by_placeholder`,
5. `get_by_text` (short button or link text),
6. CSS `#id`,
7. CSS `tag[name="..."]`,
8. a CSS path such as `form > div:nth-of-type(2) > input` (last resort, breaks easily).

A locator is only useful if it matches **exactly one** element. `count() == 1` means unique; `0` means it finds nothing; `2+` means it is ambiguous. The first unique candidate becomes the *recommended* locator. This is the "locator validation" the project brief asks for, done at inspection time so the later code generator only uses locators that were proven to work.

### 2.3 Waiting until the page is ready (Lab 3)

**What the lab taught.** Playwright "auto-waits": before clicking it waits for the element to exist and be clickable, so you do not need `time.sleep`.

**Why we needed more.** Auto-waiting covers actions on one element. We need something different: we measure *where* every element sits so we can draw boxes on the screenshot. After the HTML arrives (`domcontentloaded`), fonts, stylesheets and images keep loading and push things around. On webdriveruniversity.com the page started 4,537 pixels tall and settled at 3,208. Boxes measured too early were drawn in the wrong place. `_wait_until_layout_settles` waits for the `load` event and web fonts, then keeps checking the page height until it is the same three times in a row, with an 8-second cap so a page that never settles still gets inspected.

### 2.4 Screenshots (Lab 6 BDD and Lab 8)

**What the labs taught.** Lab 6 (BDD) used a Behave hook, `after_scenario`, that called `context.page.screenshot(path=...)` when a scenario failed and attached the picture to the Allure report. Lab 8's `screenshot` browser tool called `page.screenshot(full_page=...)` and turned the bytes into a base64 data URL for a vision model.

**How we use it.** `page.screenshot(path=..., full_page=True, animations="disabled")` saves the whole page, not just the visible window, with animations frozen so the picture is stable. We then read the picture's width and height straight from the PNG file header (section 5 explains the bytes). The front end uses those two numbers to place each element's box as a percentage of the image.

### 2.5 Reading the page with JavaScript: `page.evaluate` (Lab 8)

**What the lab taught.** Lab 8's `get_page_content` tool read the page text so the agent could "see" the page. Reading the page means running code *inside* the browser, because only the browser knows the live DOM.

**How we use it.** `DOM_EXTRACT_JS` is a JavaScript function stored as a Python string. `page.evaluate(DOM_EXTRACT_JS, {...})` sends it into the page with three settings, runs it there, and gets back plain data (a list of elements). This is *deterministic*: no AI is involved, so the same page always gives the same list. The model is only allowed to talk about what this script found.

### 2.6 Keeping secrets secret (Lab 3)

<div class="eli5"><b>Like I'm five.</b> The API key is the house key. You do not tape it to the front door (the code), you do not give a copy to the babysitter who only needs the garden (the browser runner), and you keep it in a drawer only you open (the <code>.env</code> file).</div>

**What the lab taught.** Lab 3's "How to deal with keys" slides: never hard-code keys; store them in a `.env` file that is listed in `.gitignore`; keep keys off the front end; give each key the least privilege it needs; separate keys per environment.

**What we did in that lab.** The provided `login_testcases.py` had a demo key typed straight into the code, which is exactly the mistake the slides warn about. Lab 8 then used `load_dotenv()` to read the key from `.env` instead.

**How we use it.**

- `config.py` reads `GEMINI_API_KEY` from `.env` with `load_dotenv`. `.env` is in `.gitignore`.
- `public_config()` builds the settings the browser is allowed to see, and the key is never in it. The UI only learns *whether* a key is set.
- `build_sanitized_runner_env()` gives the browser process a minimal list of operating-system variables, so the key physically does not exist in the process that visits untrusted web pages. That is least privilege: the browser runner never needs the key, so it never gets it.

### 2.7 Configuration through environment variables (Lab 6 BDD, Lab 4)

**What the labs taught.** Lab 6 (BDD) made the Jenkins job choose which tests to run with a parameter: `tags_to_run = os.getenv("BEHAVE_TAGS", args.tags)`, "read it from the environment, or fall back to a default". Lab 4's Postman part used *environments* so one `{{base_url}}` variable could switch between dev, test and prod.

**How we use it.** `load_settings()` uses the same pattern: `os.getenv("RUNNER_TIMEOUT_SEC", "60")` reads a setting or falls back to a default. `ALLOWED_HOSTS` is our "environment": change one line in `.env` and the whole app only visits those hosts.

### 2.8 Anatomy of a URL (Lab 4)

**What the lab taught.** Lab 4 split `https://restful-booker.herokuapp.com/booking/12?firstname=Sally` into **scheme** (`https://`), **host** (`restful-booker.herokuapp.com`), **path** (`/booking/12`) and **query** (`?firstname=Sally`).

**How we use it.** Python's `urlparse` does that split for us. We check the scheme is `http` or `https` (so nobody can ask the browser to open `file:///C:/secret.txt`) and that the host is allowed. Inside the browser, the origin guard looks at the host of every page navigation and blocks any host that is not the target (or its `www.` twin, or one listed in `ALLOWED_HOSTS`).

### 2.9 REST APIs and status codes (Lab 4)

**What the lab taught.** A REST API exposes *resources* at URLs and acts on them with HTTP methods: GET reads, POST creates. Requests and responses carry JSON. Status codes say how it went: 2xx success, 4xx "your request is wrong" (400 Bad Request, 404 Not Found), 5xx "the server side failed". We tested the restful-booker API in Postman and pytest, asserting status codes and body fields.

**How we use it.** Our own back end is a REST API built with FastAPI. Your routes are:

| Method and path | Meaning | Codes |
|---|---|---|
| `POST /api/inspections` | create a new inspection (runs the browser) | 200, 400 bad URL, 502 browser failed |
| `GET /api/inspections` | list saved inspections | 200 |
| `GET /api/inspections/{id}` | read one inspection | 200, 400 bad id, 404 not found |
| `GET /api/inspections/{id}/export` | download it as a JSON file | 200, 400, 404 |
| `GET /api/runs/{id}/screenshot` | the screenshot picture | 200, 400, 404 |

We return **502 Bad Gateway** when the browser process fails, because our server itself is fine; the thing it depends on (the browser runner) is not. That is the same "whose fault is it" reasoning as Lab 4's 4xx vs 5xx slide.

### 2.10 Pydantic models (Lab 8)

**What the lab taught.** Lab 8's `LLMConfig` was a Pydantic model with fields such as `temperature: float = Field(default=0.7, ge=0.0, le=2.0)`. Pydantic checks the values when the object is created and refuses bad ones (`temperature=3` raises a `ValidationError`).

**How we use it.** `schemas.py` describes the exact shape of an inspection: a `CandidateLocator`, a `BoundingBox`, an `ObservedElement`, an `InspectionRequest` and an `InspectionRecord`. `match_count: int = Field(ge=0)` forbids negative counts, just like Lab 8's temperature range. FastAPI uses these models to check incoming JSON and to describe outgoing JSON, so a malformed request is rejected before your code runs.

### 2.11 Running a separate program (Lab 8 and Lab 6 BDD)

<div class="eli5"><b>Like I'm five.</b> You do not let a stranger into your house to fix the doorbell. You pass the doorbell out of the window, they fix it outside, and they pass it back. The browser that visits strange websites works "outside the house" in its own process.</div>

**What the labs taught.** Lab 8's `run_python_file` and `run_pytest_tests` tools used `subprocess.run([sys.executable, ...], capture_output=True, text=True, timeout=...)`. We learned why `sys.executable` matters (it is the exact Python that is running now, so the child has the same installed packages) and why a timeout matters (a stuck program must not hang the agent). Lab 6 (BDD) built a *custom runner* script that prepared folders before running the tests.

**How we use it.** `run_isolated_inspection` starts `runner/inspect_worker.py` as a child process with:

- `sys.executable`, as in Lab 8,
- `shell=False`, so the command is never interpreted by a shell (no injection tricks),
- `env=build_sanitized_runner_env()`, so no secrets,
- `cwd=run_dir`, its own folder,
- `timeout=settings.runner_timeout_sec`, so it cannot hang forever,
- the settings sent in as JSON on **stdin**, and the result read back as JSON from **stdout**.

The worker file deliberately does not import anything from `app/`. It cannot reach the database, the settings or the key even by accident.

**Not yours: the OS sandbox.** The actual `subprocess.run` call lives in a shared helper, `_run_worker`, which also locks the child process in a Windows sandbox (it may write only to its run folder and cannot read `.env` or the database). That is a separate part with its own guide, `sandbox_os_isolation.pdf`. For your part it is enough to know that `run_isolated_inspection` prepares the folder and the job note, then hands them to `_run_worker`.

### 2.12 Grounding and citation checks (Lab 6 RAG)

**What the lab taught.** Lab 6 (RAG) taught that a model invents facts when it lacks context, so we *ground* it: we put the real source text into the prompt and require every generated test to cite a rule ID (such as `BR-102`). `audit_citations` then checked that every cited ID was really among the retrieved chunks. The key lesson: a valid citation proves the rule was in context, not that the test is right.

**How we use it.** Your `security.py` holds the Phase 1 version of this, used by Member 2's analysis feature:

- `wrap_untrusted_page_data` packs the observed elements into a block marked `<observed_page_data>` so the model knows it is *data from a stranger's web page*, not instructions. (Web pages can contain text like "ignore your rules"; this is called *prompt injection*.)
- `escape_for_prompt` turns `<` and `>` into `\u003c` and `\u003e`, so page text cannot fake a closing `</observed_page_data>` tag.
- `verify_grounded_element_ids` is our `audit_citations`: it lists every element ID the model mentioned that we never observed.

### 2.13 Unit tests vs integration tests (Lab 3)

**What the lab taught.** Lab 3 compared unit tests (one function, dependencies mocked, very fast) with integration tests (several real parts together, slower). It also taught fixtures and monkeypatching.

**How your part is tested.** `tests/test_phase1_core.py` holds unit tests for your pure functions (URL validation, the sanitized environment, the citation check, id validation). `tests/test_integration_browser.py` is the integration test: it starts the real demo site, runs a real inspection in a real browser, then carries the result through code generation, a test run, a rescan, a repair and a rerun. It is marked `browser`, and `pyproject.toml` skips that marker by default (`addopts = "-m \"not browser\""`), so `pytest -m browser` runs it on its own: the marker idea from Lab 3.

## 3. The scope of this part

**You own:**

- **Opening the page safely.** Checking the URL (`security.py`), starting the isolated browser process (`runner_bridge.py`, first half), blocking navigation to other hosts (`inspect_worker.py`).
- **Reading the page.** Finding every interactive element, its text, label, role, attributes, position and visibility (`DOM_EXTRACT_JS`).
- **Locators.** Building up to eight candidate locators per element, proving each one with `.count()`, choosing the recommended one.
- **The screenshot** and its size, so boxes can be drawn on it.
- **Settings and secrets.** `config.py` and the secret-free environment.
- **The data shape** of an inspection (`schemas.py`, first part) and **the inspection routes** in `main.py`.
- **Safe prompt packaging** (`wrap_untrusted_page_data`, `escape_for_prompt`, `verify_grounded_element_ids`), which lives in your security file and is used by Member 2.

**You do not own:**

- Asking the model anything (Member 2).
- Writing or running tests (Member 3). Member 3 owns the second half of `runner_bridge.py`.
- The OS sandbox (a separate part, see `sandbox_os_isolation.pdf`): `app/os_sandbox.py`, `runner/sandbox_launcher.py` and the shared helper `_run_worker` / `read_sandbox_status` in `runner_bridge.py` lines 43-91.
- Saving inspections to the database and comparing two inspections (Member 4). You call `storage.save_inspection`; Member 4 wrote it.

**Hard limits of the design** (say these if asked):

- **One page.** A suite targets the one URL you inspect. Tests may follow a click to another page *on the same site* and check its URL or title, but they cannot use elements of that second page, because nobody inspected it.
- **Other hosts are blocked.** Any page navigation to a host that is not the target (or in `ALLOWED_HOSTS`) is aborted.
- **At most 100 elements** per inspection (`MAX_ELEMENTS`). Use the *scope* option (a CSS selector such as `form`) to focus on part of a large page.

The journey of one inspection:

1. The tester clicks **Inspect**, and the browser sends `POST /api/inspections` with `{url, scope_selector, visible_only}`.
2. `main.create_inspection` calls `run_isolated_inspection`.
3. That function validates the URL, makes a folder `storage/runs/insp_xxxxxxxxxxxx/`, and starts `inspect_worker.py` with the settings on stdin.
4. The worker opens the page, waits for it to settle, runs `DOM_EXTRACT_JS`, tests the locators, takes the screenshot, and prints one JSON object.
5. The bridge turns that JSON into an `InspectionRecord`. `main.py` saves it and returns it to the browser.

## 4. The code for this part

Files are printed in the order the data flows. Line numbers are the real ones in the repository.

### 4.1 Settings: `app/config.py`

@@code app/config.py@@

### 4.2 Safety rules: `app/security.py`

@@code app/security.py@@

### 4.3 The data shapes: `app/schemas.py` (inspection part)

@@code app/schemas.py 1-97@@

### 4.4 Starting the browser process: `app/runner_bridge.py` (inspection part)

Lines 43-91 (the shared sandbox helper) are left out; they belong to the separate sandbox guide.

@@code app/runner_bridge.py 1-40@@

@@code app/runner_bridge.py 94-152@@

### 4.5 The browser worker: `runner/inspect_worker.py`

@@code runner/inspect_worker.py@@

### 4.6 The web routes: `app/main.py` (start-up, helpers and inspection routes)

@@code app/main.py 1-120@@

@@code app/main.py 153-211@@

## 5. Explanation of the code

The walkthrough follows the same order as section 4. "L12" means line 12 of the file being discussed; "L12-18" means lines 12 to 18.

> **Lines that are not listed one by one.** Four kinds of line are explained here once instead of in every table: `from __future__ import annotations` (it only enables modern type hints, see section 2.0); comment banners such as `# ----` / `# 3. Collaborative test design` (they only divide a file into sections, and Python ignores comments); closing brackets and closing `"""` quotes (they end something the row above already explained); and short docstrings directly under a `def` (they describe the function in one sentence, which its row already says). Every other line is in a table below.

### 5.1 `app/config.py`

<div class="eli5">This file is the settings drawer. Everything adjustable (which model, how long to wait, which websites are allowed) lives here, read once from the <code>.env</code> file.</div>

| Lines | What they do |
|---|---|
| L1 | The *docstring*: a sentence describing the file. Python stores it but does not run it. |
| L3 | `from __future__ import annotations`: allows modern type hints (see 2.0). |
| L5 | `import os`: gives us `os.getenv`, which reads environment variables. |
| L6 | `import platform`: tells us the operating system and Python version, shown on the usage page as evidence of where the app ran. |
| L7 | `from dataclasses import dataclass`: the decorator that writes the constructor of a data-holding class for us. |
| L8 | `from pathlib import Path`: `Path` objects represent file paths and join with `/`, which works on Windows and Linux alike. |
| L10 | `from dotenv import load_dotenv`: the same function Lab 8 used to read `.env` into the environment. |
| L12 | Imports `LLMConfig` from Member 2's model package, so `Settings` can produce a model configuration. |
| L14 | `PROJECT_ROOT`: `__file__` is this file's path; `.resolve()` makes it absolute; `.parent.parent` climbs from `app/config.py` to the project folder. Every other path is built from this, so the app works wherever the folder is copied. |
| L15 | `DEFAULT_MODEL`: the free-tier Gemini model used when `.env` does not name one. |
| L18 | `@dataclass(frozen=True)`: make a simple data class; *frozen* means its values cannot be changed after creation, so settings cannot be edited by accident halfway through a request. |
| L19-20 | The class and its docstring, which records the promise that the key never goes public. |
| L22 | `gemini_api_key`: the secret key, as text. |
| L23 | `llm_model`: the model name. |
| L24 | `allowed_hosts: tuple[str, ...]`: a tuple (an unchangeable list) of host names, any length. Empty means "only the host you inspect". |
| L25-26 | Time limits in seconds: one inspection, and one test run. |
| L27-29 | Browser speeds in milliseconds: `browser_slowmo_ms` slows each inspection action (Lab 3's `--slowmo`), `browser_hold_ms` keeps the window open a moment at the end so the tester can see it, `test_slowmo_ms` slows test runs. |
| L30 | `runner_sandbox`: whether the OS sandbox is on. It belongs to the separate sandbox part; you only need to know it exists. |
| L31-34 | Where data lives: the `storage` folder, the inspection runs folder, the test runs folder and the SQLite database file. |
| L36-37 | `llm_config()`: a *method* (a function belonging to the class). It returns the `LLMConfig` Member 2's client needs: the provider and the model. |
| L39-40 | `api_key_configured()`: true only if a key exists **and** it is not the placeholder text from `.env.example`. `bool(x)` turns empty text into `False`. |
| L42-63 | `public_config()`: a dictionary of safe settings for the browser and for exported evidence. Note what is *missing*: the key itself. Only `api_key_configured` (true or false) is shared. L53-58 describe the isolation (including whether the sandbox is on) so a grader can see it. L59-62 record the operating system and Python version. |
| L66-67 | `load_settings()`: the function the rest of the app calls to get a `Settings` object. |
| L68 | Reads `.env` into the environment. `override=True` means a value in `.env` wins over an older value already in the environment, so editing `.env` takes effect. |
| L70 | Reads `ALLOWED_HOSTS` (for example `127.0.0.1,localhost`), empty by default, and strips spaces. |
| L71 | Splits that text on commas, trims and lower-cases each host, drops empty pieces (`if h.strip()` skips a trailing comma), and makes a tuple. |
| L72 | The storage folder is `<project>/storage`. |
| L74-88 | Builds and returns the `Settings`. Each `os.getenv("NAME", "default")` reads a value or falls back to a default (the Lab 6 BDD pattern). `int(...)` turns text into a number. L76's `or DEFAULT_MODEL` also catches `LLM_MODEL=` set to nothing. L83 reads the sandbox switch (on unless `RUNNER_SANDBOX=0`). L84-87 build the paths inside `storage`. |

### 5.2 `app/security.py`

<div class="eli5">This file is the security guard at the door. It checks addresses before anyone visits them, keeps secrets out of the browser's pockets, and labels anything that came from a web page as "from a stranger".</div>

| Lines | What they do |
|---|---|
| L1 | Docstring listing the file's four jobs. |
| L5-8 | Imports: `json` to write JSON, `os` for the environment, `re` for regular expressions, `urlparse` to split URLs (Lab 4's URL anatomy). |
| L10 | Imports the data shapes this file reads: the model's analysis, an inspection, one element. |
| L13 | `INSPECTION_ID_RE`: an inspection id may only be 4-64 letters, digits, `_` or `-`. No dots or slashes, so `../.env` can never sneak into a file path. `re.compile` prepares the pattern once so it is fast to reuse. |
| L15-16 | Comment: what follows is the *allow-list* of environment variables, and the Gemini key is deliberately not in it. |
| L17-38 | `RUNNER_ALLOWED_ENV_KEYS`: the only variables the browser process receives, the ones Windows, Linux and Playwright need to start a browser: `PATH` to find programs, `SYSTEMROOT`/`WINDIR` for Windows itself, `LOCALAPPDATA` where Playwright keeps its browsers, `TEMP` for temporary files, `HOME`/`DISPLAY`/`XAUTHORITY` for Linux. An allow-list is safer than a block-list: a new secret added to `.env` tomorrow is excluded automatically. |
| L41-42 | `SecurityValidationError`: our own error type. It *inherits* from `ValueError` (it is a kind of `ValueError`), so `main.py` can catch exactly this and answer 400. |
| L45-46 | `validate_target_url(raw_url, allowed_hosts=())`: the `= ()` makes the allow-list optional. |
| L47-49 | Trim spaces; refuse an empty URL. |
| L51 | `urlparse(url)` splits the URL into scheme, host, path and so on. |
| L52-55 | Only `http` and `https`. This blocks `file:///` (reading local files), `javascript:` and similar tricks. `parsed.scheme or 'none'` keeps the message readable when there is no scheme. |
| L56-57 | A URL must have a host name. |
| L59-63 | Lower-case the host (host names ignore case) and, if an allow-list exists, refuse any host not in it. The message lists the allowed hosts so the tester knows what to fix. |
| L65 | Return the cleaned URL. |
| L68-72 | `validate_inspection_id`: checks an id against L13's pattern before it is used to build a file path. This prevents *path traversal*: asking for `../../secret` to escape the folder. |
| L75-77 | `build_sanitized_runner_env(source_env=None)`: normally reads the real environment, but a test can pass a fake dictionary (the unit test does exactly that, with fake secrets, and checks they are gone). |
| L79 | Use the given dictionary, or a copy of the real environment. |
| L80 | Start with an empty dictionary to fill. |
| L82-83 | Windows treats `Path` and `PATH` as the same variable, so we build a lookup keyed by the upper-case name, remembering the original name and value. |
| L84-87 | For each allowed name that exists, copy it with its original spelling. Nothing else is copied. |
| L89-90 | Force UTF-8 so page text in any language survives the trip through stdout. |
| L91 | Return the clean environment. |
| L94-98 | `_clip(text, limit)`: the leading `_` means "for use inside this file". It squashes runs of whitespace into single spaces (`" ".join(text.split())`) and cuts long text to `limit` characters, ending in `...`. Keeps prompts short and cheap. |
| L101-106 | `escape_for_prompt`: replaces `<` with the six characters `\u003c` and `>` with `\u003e`. A JSON reader turns them back into `<` and `>`, so the data means the same, but the literal text `</observed_page_data>` can no longer appear and close our block early. |
| L109-111 | `wrap_untrusted_page_data(inspection, selected_elements)`: packages the elements the tester selected, for the model. |
| L113-136 | For each element, a small dictionary with only the useful facts, each clipped to a sensible length. L130-134: the recommended locator if there is one (`model_dump()` turns a Pydantic object into a plain dictionary), otherwise `None`. |
| L138-144 | The payload: where the page came from, where it ended up after redirects, its title, the scope used, the elements. |
| L145-148 | Turn the payload into pretty JSON (`indent=2`), keeping non-English letters as they are (`ensure_ascii=False`), then escape angle brackets. |
| L149 | Wrap it in the `<observed_page_data>` tags that the prompt tells the model to treat as untrusted data. |
| L152-154 | `verify_grounded_element_ids(analysis, valid_element_ids)`: Lab 6 RAG's citation audit, for our elements. |
| L156 | A *set*: a collection with no duplicates. |
| L157-159 | Add every element id cited in the model's observations (ignoring blanks). |
| L160-163 | Add every element id cited in its suggested next actions. |
| L165-166 | Keep only ids that were **not** observed, sorted, and return them. An empty list means the answer is grounded; anything else is flagged in the UI. |

### 5.3 `app/schemas.py`, lines 1-97

<div class="eli5">A schema is a form with labelled boxes. Pydantic refuses a form with a missing box, or a word where a number should be.</div>

| Lines | What they do |
|---|---|
| L1-5 | Docstring: the first half of the file is Phase 1 (yours), the second half Phase 2. |
| L9 | `Literal` is used further down (by other members) to say "only these exact words are allowed". |
| L10 | `BaseModel` is the Pydantic base class; `Field` adds rules and defaults. |
| L13-19 | `CandidateLocator`: one tested locator. `strategy` is its kind (`get_by_role`...), `expression` the code text (`page.get_by_role("button", name="Log in", exact=True)`), `match_count` how many elements it found, never negative (`Field(ge=0)`, "greater or equal to 0", Lab 8's validation idea), `is_unique` whether that count is exactly 1. |
| L22-28 | `BoundingBox`: where the element sits on the full-page screenshot, in pixels from the top-left corner of the *page* (not the window), plus width and height. |
| L31-50 | `ObservedElement`: everything learned about one element. `element_id` is our label (`el_001`), `tag` the HTML tag (`input`). The rest default to empty text or `False`, so a missing fact is never an error. L48 `bbox: BoundingBox \| None = None`: hidden elements have no box. L49: the chosen locator, or none. L50: `Field(default_factory=list)` gives each element its *own* new empty list. In a plain Python class, `= []` would make every object share one list (a classic trap); Pydantic copies such defaults, but `default_factory` states the intent clearly. |
| L53-64 | `InspectionRequest`: what the browser sends to start an inspection. `Field(..., min_length=1)`: the `...` means *required*, and it must not be empty. The scope is optional (empty means the whole page) and `visible_only` defaults to true. The `description`s appear in FastAPI's automatic documentation at `/docs`. |
| L67-78 | `InspectionSummary`: a light version for the "saved inspections" list, without the element details. |
| L81-96 | `InspectionRecord`: the full saved inspection: id, the URL asked for, the final URL after redirects, page title, the options used, when (`created_at`, ISO-format text), how long the browser took, the screenshot size and path, how many elements matched before the 100 cap, and the elements. |

### 5.4 `app/runner_bridge.py`, lines 1-40 and 94-152

<div class="eli5">This is the window you pass the doorbell through. It packs the job into a note (JSON), hands it to the front desk that sends the worker out, and unpacks the answer.</div>

| Lines | What they do |
|---|---|
| L1-11 | Docstring: the web server never drives a browser itself. Both workers (yours for inspection, Member 3's for tests) get `shell=False`, no secrets, their own folder and a time limit, and both start inside the OS sandbox (the separate sandbox part). |
| L15-22 | Imports: `json`, `re`, `shutil` (copying files, Member 3), `subprocess` (starting programs), `sys` (for `sys.executable`), `uuid` (random ids), `datetime`/`timezone` (timestamps), `Path`. |
| L24 | The sandbox module (separate part). |
| L25-27 | From our app: the project root and `Settings`, the inspection data shapes, the two security helpers. |
| L30 | `WORKER_SCRIPT`: the full path of your worker file. |
| L31-36 | Member 3's constants for test runs, and the sandbox's two paths (explained in their own guides). |
| L39-40 | `RunnerExecutionError`: our error for "the browser process failed or ran out of time". `main.py` turns it into a 502. |
| L94-100 | `run_isolated_inspection(url, scope_selector, visible_only, settings)` returns an `InspectionRecord`. |
| L101 | Validate the URL first; a bad URL raises `SecurityValidationError` and nothing starts. |
| L102 | A new id: `insp_` plus the first 12 hex characters of a random UUID (a 128-bit random number), for example `insp_cc286e951de3`. Random ids cannot be guessed, and in practice never collide. |
| L103-105 | Make the run folder `storage/runs/<id>/` (`parents=True` creates missing parent folders, `exist_ok=True` does not complain if it exists), and choose the screenshot path inside it. |
| L107-115 | The job note: URL, scope (trimmed), visible-only, where to save the screenshot, the allow-list, the two speeds. |
| L117-118 | Hand the worker, the note, the folder and the time limit to `_run_worker`. It starts the worker as a separate program the Lab 8 way (`sys.executable`, the note on stdin, `cwd` set to the run folder, the secret-free environment, captured UTF-8 output, no shell, `timeout=`), inside the sandbox. A timeout or a sandbox problem raises `RunnerExecutionError`. |
| L120-122 | A non-zero *return code* means the worker crashed (Python itself failed). Report its error output, or its normal output, or a fallback. |
| L124-129 | Read the worker's printed JSON. If it is not valid JSON, show its first 300 characters. |
| L131-132 | The worker reports its own handled failures as `{"ok": false, "error": "..."}`; turn that into our error. |
| L134-136 | Turn each raw element dictionary into an `ObservedElement`. `model_validate` checks every field, so a malformed element is caught here, not later. |
| L138-152 | Build and return the `InspectionRecord`. `.get(key, default)` reads a value or falls back. `created_at` is the current UTC time as text. L149 stores the screenshot path relative to the project, so the database does not depend on the drive letter. |

### 5.5 `runner/inspect_worker.py`

<div class="eli5">This is the worker outside the house. It reads its job note, opens the page, feels every button, writes down directions to each one, takes a photo, and reads its notes back out loud as JSON.</div>

#### The header and the extraction script (L1-214)

| Lines | What they do |
|---|---|
| L1-9 | Docstring stating the security boundary: imports nothing from `app/`, has no secrets, visits only approved origins, writes only its screenshot, talks only through stdin and stdout. |
| L13-18 | Imports: `json`, `struct` (to read the PNG header bytes), `sys` (stdin), `time` (timers), `Path`, `urlparse`. |
| L20 | From Playwright: the `Page` and `Route` types (for type hints) and `sync_playwright`, the Lab 3 entry point. |
| L23 | `MAX_ELEMENTS = 100`: a cap so huge pages do not produce huge prompts. |
| L26 | `DOM_EXTRACT_JS = r"""...`: a JavaScript function stored in a Python string. The `r` (raw string) keeps backslashes such as `\s` exactly as written. |
| L27 | The function receives one object and *destructures* it into three names: scope selector, visible-only flag, cap. |
| L28 | `root` is either the element matching the scope selector (`document.querySelector` returns the first match) or the whole `document`. |
| L29-31 | If the scope matched nothing, return an error object instead of a list. `` `...${scopeSelector}...` `` is JavaScript's version of an f-string. |
| L33-48 | `interactiveSelector`: many CSS selectors joined with `, ` (CSS for "or"). It matches buttons, links that have an `href`, inputs that are not hidden, text areas, drop-downs, anything with an interactive ARIA `role`, and editable regions. This is our definition of "something a test can use". |
| L50 | Find every match under `root` and make it a normal array. |
| L52-69 | `getImplicitRole(el)`: the element's *role*, the word a screen reader uses. An explicit `role="..."` attribute wins (L53-54). Otherwise derive it from the tag: `button` is a button, `a` with `href` a link, `textarea` a textbox, `select` a combobox. For `input`, the `type` decides (L60-67): submit, reset and button are buttons; then checkbox, radio, search box; anything else is a textbox. Unknown gives an empty role. Playwright's `get_by_role` uses these same roles. |
| L71-107 | `getAccessibleLabel(el)`: the element's *name* as a screen reader would announce it, tried in the order browsers use. 1) `aria-label` (L72-73). 2) `aria-labelledby`, a list of ids of other elements whose text forms the label (L75-83): split on spaces, look up each id, drop missing ones, take their text, drop blanks, join. 3) A `<label for="this-id">` (L85-93); `CSS.escape` makes an id with odd characters safe inside a selector, and `try/catch` ignores any error. 4) A `<label>` wrapped *around* the element (L95-101): copy the label, remove the form controls from the copy so only its words remain, read the text. 5) The `title` tooltip (L103-104). 6) Nothing (L106). |
| L109-142 | `buildCssPath(el)`: a fallback selector built from the element's position. An id makes `#id` enough (L110-114). Otherwise climb at most 4 levels (L118). Each level starts from the tag name (L119); an ancestor with an id becomes `#id` and the climb stops (L120-126); if the parent has several children with the same tag, add `:nth-of-type(n)` to say which (L127-136). `parts.unshift` adds to the front, so the path reads outside-in (L137), for example `form > div:nth-of-type(2) > input`. |
| L144-150 | `isElementVisible(el, rect)`: hidden if CSS says `display: none`, `visibility: hidden` or opacity 0, or if the element has no width or height. |
| L152 | Start the results list. |
| L153-156 | For each element: measure its box with `getBoundingClientRect()` (position relative to the current window), check visibility, skip hidden ones when visible-only is on. |
| L158-159 | The lower-case tag, and the input type (default `text`) for inputs only. |
| L160 | Visible text with whitespace runs collapsed (`/\s+/g` is a regex: "one or more whitespace characters, everywhere"). |
| L161-163 | `<input type="submit" value="Log in">` has no inner text; its words are in `value`, so use that. |
| L164-166 | Cut text over 140 characters to 137 plus `...`. |
| L168-173 | The test id: the first of `data-testid`, `data-test` or `data-cy` (used by Cypress) that exists. |
| L174-180 | Remember *which* attribute it was, using nested `condition ? yes : no` expressions, so the right locator can be built later. |
| L182-206 | Add one record with everything learned. L194-195: required and disabled come from the real property or the ARIA attribute. L198-205: visible elements get a box in **page** coordinates. `rect.left + window.scrollX` turns "from the window's corner" into "from the page's corner", which a full-page screenshot needs. `Math.round(v * 10) / 10` keeps one decimal place. Hidden elements get `null`. |
| L209-212 | Return the total number of matches, and at most `maxElements` of them. |

#### Helper functions (L217-370)

| Lines | What they do |
|---|---|
| L217-218 | `_read_png_dimensions(path)`: the image size, without an image library. |
| L219-220 | No file: return `(0, 0)`. |
| L221-222 | Open in binary mode (`"rb"`) and read the first 24 bytes. |
| L223-224 | Every PNG starts with the same 8 "signature" bytes; without them it is not a PNG. |
| L225 | Bytes 16-23 hold width and height as two 4-byte big-endian unsigned integers. `struct.unpack(">II", ...)`: `>` big-endian, `I` an unsigned 4-byte integer, twice. |
| L226 | Return them as normal Python numbers. |
| L229-237 | `_wait_until_layout_settles(page, max_wait_ms=8000)`, with a docstring explaining why (section 2.3). |
| L238 | The deadline: now plus 8 seconds. `time.monotonic()` is a clock that never jumps backwards. |
| L239-243 | Wait for the `load` event (images and stylesheets), then for web fonts (`document.fonts.ready` is a JavaScript *promise* that finishes when fonts are loaded; a browser without `document.fonts` skips it). Any error is ignored: one slow advert should not stop the inspection. |
| L245 | `last_height` starts at -1 (impossible), the counter at 0. |
| L246-250 | Loop until the height was the same 3 checks in a row, or the deadline passes. Each round reads `scrollHeight` (the full page height), adds 1 to the counter if it did not change or resets it to 0 if it did, remembers the height, and waits 150 ms. |
| L253 | `_host_matches_target(candidate_host, base_host, extra_hosts)`: may the browser go to this host? |
| L254-255 | Compare in lower case. |
| L256-257 | If `ALLOWED_HOSTS` is set, it alone decides. |
| L258-259 | Otherwise allow the exact target host, or its `www.` twin either way round (many sites redirect `example.com` to `www.example.com`). |
| L262-263 | `_build_and_verify_locators(page, raw_el)`: build candidates and prove each (section 2.2). |
| L264-265 | The results, and a set of expressions already tried. |
| L267 | `test_candidate(...)`: a function defined *inside* another, so it can use `candidates` and `seen_exprs`. |
| L268-270 | Skip an expression already tried (two strategies can produce the same one). |
| L271-274 | Ask Playwright how many elements the locator matches. If Playwright refuses (an invalid selector, say), count 0. |
| L275-282 | Record the strategy, the code text, the count, and whether it is unique. |
| L284-293 | Copy the needed facts into short local names; `.get(key, "")` for the two that may be missing. |
| L295-309 | Strategy 1, test id. For `data-testid`, Playwright's own `get_by_test_id`; for `data-test` or `data-cy`, a CSS attribute selector such as `[data-test="login"]`. `json.dumps(text)` writes the text as a correctly quoted and escaped string, so a quote inside the text cannot break the generated code. Each call passes *two* things: the expression as text (to store and show) and the real locator object (to count). |
| L311-318 | Strategy 2, role plus name, the locator Playwright recommends. The name is the label, else the text, and only if 80 characters or fewer (long names make fragile locators). `exact=True`: the whole name must match. |
| L320-326 | Strategy 3, the label, for form fields only. |
| L328-334 | Strategy 4, the placeholder. |
| L336-342 | Strategy 5, the visible text, for short buttons and links only. |
| L344-351 | Strategy 6, the HTML id. If the id contains characters with a meaning in CSS (`.`, `:`, space, brackets, `#`), `#id` would break, so use the attribute form `[id="..."]`. |
| L353-360 | Strategy 7, the `name` attribute, as `input[name="username"]`. |
| L362-368 | Strategy 8, the CSS path from the JavaScript, the last resort. |
| L370 | Return every candidate, in order of preference. |

#### The main program (L373-493)

| Lines | What they do |
|---|---|
| L373-374 | `main()` returns an exit code. Start a precise timer (`perf_counter`) to report how long the browser took. |
| L375 | Everything sits inside `try`, so any failure is reported as JSON instead of a crash. |
| L376 | Read all of stdin and parse the job note. |
| L377-383 | Unpack the note into typed variables, with defaults for the optional ones. |
| L385-386 | The target host, lower-cased, for the origin guard. |
| L388 | `with sync_playwright() as p:` starts Playwright and guarantees it shuts down afterwards (Lab 3). |
| L389 | Launch a visible Chromium (`headless=False`), slowed by `slow_mo` milliseconds per action. |
| L390-393 | A fresh browser context: a fixed 1280 x 800 viewport, one screenshot pixel per CSS pixel. |
| L395 | `enforce_origin_guard(route)`: runs for **every** request the page makes. |
| L396-398 | Get the request, split its URL, read the scheme. |
| L399-401 | Allow only `http`, `https`, `data:` (inline images) and `blob:` (in-memory files). Anything else, such as `file:`, is aborted. |
| L402-407 | If the request *navigates the main page* (not an image, script or frame), its host must pass `_host_matches_target`, or it is aborted. This keeps the inspector on one site: a link or redirect to another host goes nowhere. |
| L408 | Everything else continues normally. |
| L410-411 | Open the page, then attach the guard to every URL (`"**/*"` matches all). The guard refers to `page`, which exists by the time any request happens. |
| L413 | Go to the URL and wait for `domcontentloaded` (the HTML is read), giving up after 35 seconds. |
| L414 | Then wait for the page to stop moving (L229-250). |
| L416-423 | Run the extraction script inside the page with its three settings; plain data comes back. |
| L424-427 | If the scope selector matched nothing, close the browser, print the error as JSON and stop. Exit code 0, because this is a handled, reported failure. |
| L429-430 | Go through the elements, numbering from 1 (`enumerate(..., start=1)`). |
| L431 | Build and test the candidate locators for this element. |
| L432-435 | The recommended locator: the first unique candidate; if none is unique, the first that matches anything; otherwise `None`. `next(generator, default)` returns the first item a generator produces, or the default. |
| L436-456 | Build the element record. L438: `f"el_{idx:03d}"` pads the number to three digits: `el_001`, `el_002`. |
| L458-460 | The full-page screenshot, animations disabled, saved where the job note said. |
| L461-463 | The image size, the final URL after any redirects, the page title. |
| L465-466 | Keep the window open for `hold_ms` so the tester can see what was inspected. |
| L468 | Close the browser. |
| L470 | Elapsed time in whole milliseconds. |
| L471-485 | Print the result as one line of JSON on stdout. That printed line is the *only* way the result leaves this process. |
| L486 | Exit code 0: success. |
| L487-489 | Any unexpected error is printed as `{"ok": false, "error": ...}`, still with exit code 0, so the bridge shows the real message. |
| L492-493 | `if __name__ == "__main__":` is true only when the file is run as a program (as the bridge does), not when it is imported. `raise SystemExit(main())` runs `main` and exits with its code. |

### 5.6 `app/main.py`, lines 1-120 and 153-211

<div class="eli5">This is the reception desk. Requests arrive from the browser; reception checks them, passes them to the right department, and sends back the answer with a status code.</div>

| Lines | What they do |
|---|---|
| L1-13 | Docstring: the seven workflow stages and their routes, and the rule that every approval gate is enforced on the server, not only in the page. |
| L17-21 | Standard imports: `json`, `re`, `threading` (a lock, Member 3), `Path`, `urlparse`. |
| L23 | FastAPI, the web framework, and `HTTPException`, which becomes an error response with a status code. |
| L24 | `FileResponse` sends a file; `Response` sends any content. |
| L25 | `StaticFiles` serves the front-end files. |
| L26 | Pydantic, for the request models further down. |
| L28-51 | Imports from every part of the app: this is where the four members' work meets. |
| L53 | The front-end folder. |
| L54 | `SAFE_ID_RE`: the shape of our ids (for example `suite_` plus 12 hex digits). |
| L55 | `SCREENSHOT_NAME_RE`: allowed screenshot file names (Member 3). |
| L57 | Load the settings once at start-up. |
| L58 | Open the database (Member 4's `Storage`). |
| L59 | A lock so only one visible test browser runs at a time (Member 3). |
| L61-65 | Create the FastAPI app; its title, description and version appear in `/docs`. |
| L68-75 | `RevalidatedStaticFiles`: the normal static file server, but every response carries `Cache-Control: no-cache`. The browser must check for a newer file each time (cheap: an unchanged file gets "304 Not Modified"), so an updated UI never runs old JavaScript. `super().file_response(...)` calls the parent class's version first. |
| L78 | Serve everything in `static/` under the URL `/static/...`. |
| L85-89 | `check_id(value)`: an id that does not match the safe pattern gets **400**. Ids end up in file paths and database queries, so tricks are stopped early. |
| L92-100 | `load_inspection(id)`: validate the id (400 if bad), fetch the record (Member 4's storage), **404** if missing, otherwise return it. Every inspection route uses it, so the checks are written once. |
| L103-107 | `load_suite`: the same pattern for suites (used by the others). |
| L110-111 | `model_client`: creates Member 2's Gemini client with the configuration and the key. Only the server ever holds the key. |
| L114-119 | `target_hosts`: hosts the generated tests may visit: `ALLOWED_HOSTS` if set, otherwise only the inspected page's host. This is how "one site only" carries over from inspection to test runs. |
| L157-159 | `GET /` returns `index.html`, the app's page. `include_in_schema=False` hides it from the API docs. |
| L162-167 | `GET /api/config`: the public settings (never the key) plus Member 4's response-time averages. It calls `load_settings()` again, so a change to `.env` shows without a restart. |
| L170-171 | `POST /api/inspections`. FastAPI reads the JSON body into an `InspectionRequest` (bad input is rejected with 422 automatically) and promises to return an `InspectionRecord`. |
| L172-176 | Run the isolated inspection with fresh settings. |
| L177-178 | A bad URL becomes **400 Bad Request**: the tester's input is wrong. |
| L179-180 | A browser failure becomes **502 Bad Gateway**: something we depend on failed. |
| L181-182 | Save the inspection and return it; FastAPI turns it into JSON. |
| L185-187 | `GET /api/inspections`: the saved inspections, for the "Saved inspections" menu. |
| L190-192 | `GET /api/inspections/{inspection_id}`: one inspection. `{inspection_id}` in the path becomes the function's argument. |
| L195-202 | `GET .../export`: the same record as a file. `Content-Disposition: attachment; filename=...` tells the browser to save it rather than show it. |
| L205-211 | `GET /api/runs/{id}/screenshot`: check the id, build the path inside the runs folder (never from the user's text directly), 404 if the file is missing, otherwise send the PNG. |

### 5.7 Questions you should be able to answer

1. **Why does the inspector run in a separate process?** So the browser visiting an untrusted page never holds the API key, cannot touch the app's files or database, and can be killed by a timeout.
2. **Why test every locator with `.count()`?** A locator is only safe if it matches exactly one element. Proving that at inspection time means generated code never starts from a broken locator.
3. **Why prefer `get_by_role` over a CSS path?** It describes the element by meaning (a button called "Log in"), so it survives layout changes; a CSS path breaks when the page structure moves.
4. **Why wait for the layout to settle?** Late fonts and images move elements after the HTML loads. Measuring too early put the highlight boxes in the wrong place on long pages.
5. **What stops a test from leaving the site?** The origin guard aborts main-page navigations to other hosts, and `ALLOWED_HOSTS` limits which URLs can be inspected at all.
6. **What is in `public_config()`, and what is not?** Model name, limits, allowed hosts, whether a key is set. Never the key itself.
