# Member 4: Maintenance and Tracking

**Interlock team guide, written to be read from scratch.**

You own the app's memory, and its answer to "the page changed, now what?". Your storage code keeps every inspection, every model call (with its tokens and time), every version of every plan and every piece of code, every test run, and every maintenance report. Your maintenance code rescans a page that has changed, compares it with the page the tests were built on, works out which elements are unchanged, changed, ambiguous or removed, proposes repairs backed by evidence, and applies a repair only after the tester approves it at **Gate 3**. Your versioning code shows the difference between any two versions and restores old ones without ever rewriting history.

How to read this guide:

- **Section 1** is a checklist of the lab ideas your part uses.
- **Section 2** explains each idea from zero, says which lab it came from and what we did in that lab, then shows where it appears in your code.
- **Section 3** draws the border around your part.
- **Section 4** is your code, printed exactly as it is in the repository, with line numbers.
- **Section 5** walks through that code, block by block, until every line has been explained.

<div class="eli5"><b>The one-sentence version.</b> You are the librarian and the detective. The librarian keeps a copy of every draft and never throws one away. When the shop rearranges its shelves, the detective compares the old photo with the new one, says "the 'Log in' sign is now called 'Sign in', I'm sure of it", or "there are two 'Reset' signs now, you pick", and changes the map only when the boss agrees.</div>

## 1. Which lab concepts this part uses

| # | Concept | Lab | Where it shows up in your code |
|---|---|---|---|
| 1 | Why UI tests break when a page changes | Lab 4 ("API tests don't break when a CSS class changes"), Lab 3 (locators) | the whole of `maintenance.py` |
| 2 | Similarity scores for ranking, not probabilities | Lab 6 RAG (embeddings, cosine distance) | `similarity()` |
| 3 | Top-K retrieval | Lab 6 RAG (retrieve the top 3 chunks) | `candidates = scored[:3]` |
| 4 | Filtering before ranking | Lab 6 RAG (metadata filter `feature="MFA_Login"`) | tag/role check in `similarity()`, `MIN_SCORE` |
| 5 | Update your data, not the model | Lab 6 RAG (re-index when the spec changes) | rescan instead of rewriting tests |
| 6 | Regression testing: rerun what a change affects | Lab 4, Lab 6 BDD (`@regression` tag) | `affected_cases`, rerun |
| 7 | Keeping the test's intent: never weaken a check | Lab 4 (assert the body, not just the status), Lab 6 RAG (groundedness) | `intent_signature` |
| 8 | Observability: logging every model call with tokens and time | Lab 8 (Langfuse tracing), Lab 4 (response time assertions) | `llm_calls` table, latency averages |
| 9 | REST: POST creates, PUT replaces, GET reads; idempotency | Lab 4 | restore creates a new version |
| 10 | Status codes, including 409 Conflict | Lab 4 | rescan, repair, versions routes |
| 11 | SQL injection, and parameterised queries | Lab 4 (CSV row `L05 sql injection attempt`) | every `?` in `storage.py` |
| 12 | Report history and trends | Lab 6 BDD (Jenkins build history, Allure trends) | runs, reports, version history |
| 13 | Diff review | Lab 4 (Debugging using AI: verify with a diff review) | `versioning.diff_versions` |
| 14 | Fixtures with temporary resources | Lab 3 (fixtures, set-up and clean-up) | the `store` test fixture (`tmp_path`) |

## 2. The concepts, explained

### 2.0 Python and SQL basics you will meet

The general Python basics are in Member 1's guide, section 2.0. You also need:

- **SQLite.** A complete database stored in one file (`storage/assistant.db`). Python has it built in (`import sqlite3`). No server to install.
- **Table, row, column.** A table is a grid. Each row is one record (one inspection); each column is one field (`page_title`).
- **SQL.** The language for talking to the database. `CREATE TABLE` makes a table; `INSERT INTO ... VALUES (...)` adds a row; `SELECT ... FROM ... WHERE ...` reads rows; `UPDATE ... SET ... WHERE ...` changes rows; `ORDER BY ... DESC` sorts newest first; `LIMIT 30` takes the first 30.
- **Primary key.** A column whose value is unique per row (`inspection_id`), so each row can be found exactly.
- **Storing JSON in a column.** For nested data (a list of elements, a whole test run) we store JSON text in one column and turn it back into Pydantic objects when we read it. Simple, and the data shape is still checked on the way out.
- **`@staticmethod`.** A function that lives inside a class but does not need `self` (it does not use the object's data).
- **`**kwargs` and `**dict(row)`.** `def update_suite(self, suite_id, **fields)` accepts any number of named arguments as a dictionary. `Suite(**dict(row))` does the reverse: it turns a dictionary into named arguments.

### 2.1 Why UI tests break (Lab 4, Lab 3)

**What the labs taught.** Lab 4's "Why test APIs?" slide said API tests are *more stable* than UI tests because "they don't break when a button or CSS class changes". Lab 3 found elements with locators such as `input[name='first_name']`, which break as soon as the developer renames that field.

**How we use it.** This is exactly the problem your part solves. Developers rename buttons, move fields and add elements. A test whose locator no longer finds its element fails, even though the application may be fine. The project brief asks for *assisted maintenance*: rescan the page, flag the changes, propose evidence-backed repairs, and ask the tester when a match is not clear.

Our demo shows all of it. Page v2 renames "Log in" to "Sign in" (a clear change) and adds a second "Reset" button (an ambiguous change).

### 2.2 Similarity scores (Lab 6 RAG)

<div class="eli5"><b>Like I'm five.</b> Two photos of a kid a year apart. Same name tag? Big clue. Same shirt? Small clue. Standing in the same spot? Another clue. Add up the clues and you get a score. A high score means "probably the same kid", not "certainly".</div>

**What the lab taught.** Lab 6 (RAG) turned text into embedding vectors and ranked chunks by **cosine distance**. The lab stressed that this is a *ranking score*, not the probability that a chunk is correct.

**How we use it.** We do not need embeddings: our elements already have named attributes. `similarity(old, new)` compares eight attributes, each with a *weight* (stable identifiers count more than visible text, because text changes more often):

| Attribute | Weight |
|---|---|
| `data_testid`, `html_id` | 3.0 |
| `element_name` | 2.5 |
| `accessible_label`, `placeholder`, `visible_text` | 2.0 |
| `input_type`, `href` | 1.0 |
| position on the page (within 60 px) | 1.0 |

The score is *matched weight / total weight*, between 0 and 1. Attributes empty on both elements are skipped, because they tell us nothing. Like Lab 6's distance, the score is for **ranking**, and the explanation shown to the tester says "41% match", not "41% sure". It is also deterministic (no model call), so the same two pages always give the same evidence.

### 2.3 Top-K and filtering before ranking (Lab 6 RAG)

**What the lab taught.** Lab 6 retrieved the **top 3** (top-K) most similar chunks, and showed that a **metadata filter** (`where={"feature": "MFA_Login"}`) removes irrelevant chunks *before* ranking; without it, a question about token expiry also pulled in the password-reset rule.

**How we use it.**

- **Filter first.** `similarity` returns 0 at once if the tag *and* the role both differ: a button is never compared with a text field. Then `MIN_SCORE = 0.30` drops weak matches.
- **Top-K.** We keep the 3 best candidates per element, and show them to the tester.

### 2.4 Update the data, not the model (Lab 6 RAG)

**What the lab taught.** One reason to use RAG: when the spec changes, you re-index the documents immediately instead of retraining a model.

**How we use it.** When the page changes, we **re-inspect** it (Member 1's inspector, run again) and remap the plan's element IDs onto the new inspection. The steps, values and expected results do not change. The code is regenerated from the repaired plan with the same templates.

### 2.5 The four outcomes, and why we refuse to guess

For every element the approved plan uses, `compare_inspections` decides one of four outcomes:

| Status | Meaning | What happens |
|---|---|---|
| **unchanged** | the old locator still finds exactly one element, and it is the best match | nothing to do |
| **changed** | the old locator broke, but exactly one new element is a clear match with a unique locator | a repair is proposed, with the attribute evidence |
| **ambiguous** | several elements are about equally likely, or the best one cannot be located uniquely | the tester must pick |
| **removed** | nothing on the new page looks like it | the tester must decide what to do with the test |

"Clear" means the best score beats the runner-up by at least `CLEAR_LEAD = 0.15` (15 points). In the demo, the two "Reset" buttons score the same, so the assistant says it "will not guess" and shows both. This is the project brief's "clarify ambiguous matches with the tester".

### 2.6 Regression testing: rerun what changed (Lab 4, Lab 6 BDD)

**What the labs taught.** Lab 4: tests are "easy to automate and run on every commit". Lab 6 (BDD) tagged scenarios `@regression` and ran them with `--tags=@regression` from Jenkins.

**How we use it.** After a repair, `apply_repair` returns `affected_cases`: the cases that used a repaired element (`cases_using_elements`, from Member 2's `plans.py`). The Rescan page then offers one button, "Approve code vN and rerun N affected tests", which approves the regenerated code (Gate 2) and runs only those cases, so the tester reruns exactly what the change could have broken. That is the "repair a locator change, rerun" step of the required demo.

### 2.7 Keeping the test's intent (Lab 4, Lab 6 RAG)

**What the labs taught.** Lab 4's negative-test lesson: "a status code alone can lie, always assert the body too", meaning a weaker assertion can pass while behaviour is wrong. Lab 6 (RAG): every test must stay tied to its rule.

**How we use it.** A repair may change **only which element** a step points at. `intent_signature(plan)` lists every case's actions, typed values, and expected results (kind, value, basis), with the element IDs left out. `apply_repairs` compares the signature before and after the repair and **refuses** if anything else changed. So a repair can never quietly weaken an assertion, delete a check or alter what a test proves.

### 2.8 Observability: tokens and time for every call (Lab 8, Lab 4)

**What the labs taught.** Lab 8's extra step traced the agent with Langfuse: every LLM call and tool call recorded in a tree, with the model and the timing. Lab 4 asserted *response time* ("under an agreed limit", for example `pm.response.responseTime` below 3000 ms).

**How we use it.** The brief asks us to show, per model call, the tokens and response time, plus averages for the session and per page. The `llm_calls` table is our trace log: purpose (analysis, test design, revision), model, model version, prompt, output and total tokens, whether the counts came from the provider or are estimated, model response time, browser time (kept separate), and whether the answer was reused from the cache. `get_latency_averages` averages **only fresh calls**: a reused answer costs 0 ms of model time and would make the average look better than it really is.

The cache: `compute_request_hash` makes a *fingerprint* (SHA-256) of everything that defines an analysis question. Same question, same fingerprint, so `find_cached_analysis` can reuse the earlier answer instead of spending free-tier quota. The tester can force a fresh call.

### 2.9 REST: create, never overwrite (Lab 4)

**What the lab taught.** Lab 4: GET reads, POST creates, PUT replaces, PATCH changes part, DELETE removes. *Idempotent* means "doing it 10 times is the same as doing it once" (GET, PUT, DELETE are; POST is not: 10 calls create 10 bookings).

**How we use it.** Versions are never edited or deleted. Every change, including a **restore**, *creates* a new version (a POST). Restoring version 2 when version 5 is the latest makes **version 6**, a copy of 2. The history stays complete and auditable, and the brief's "restore" requirement is met without losing anything. The copy is unapproved, so it must pass its gate again.

### 2.10 409 Conflict (Lab 4)

**What the lab taught.** 4xx means the client's request cannot be done.

**How we use it.** 409 means "the request is well-formed, but the current state does not allow it". Rescanning before a plan is approved, applying a repair twice, or applying a repair after the plan changed: all 409.

### 2.11 SQL injection and parameterised queries (Lab 4)

**What the lab taught.** Lab 4's login CSV had a row `L05, sql injection attempt, ' OR '1'='1`: input crafted to change a database query, the classic attack.

**How we use it.** Every query uses `?` placeholders, and the values are passed separately: `conn.execute("SELECT * FROM suites WHERE suite_id = ?", (suite_id,))`. The database treats the value as data, never as SQL, so `' OR '1'='1` is just a strange ID that matches nothing. The one place that builds SQL text (`update_suite`) only inserts a column name from a fixed allow-list, never from the request.

### 2.12 History and trends (Lab 6 BDD)

**What the lab taught.** Jenkins kept a **build history**, and the Allure report showed **trends** across runs.

**How we use it.** The Versions page lists every plan and code version (source, note, approval), and the Run page lists earlier runs. Every run records the exact code version and plan version it executed, so any result can be traced back to exactly what ran.

### 2.13 Diff review (Lab 4)

**What the lab taught.** Lab 4 ended its AI-debugging advice with: always verify with tests, a **diff review** and linting.

**How we use it.** `diff_versions` produces a *unified diff*, the same format `git diff` and code-review tools use: lines starting `-` were removed, `+` were added, and a few unchanged lines around each change give context. After a repair, the code diff shows only the one changed locator line, because Member 3's generator keeps the old attribute names (`keep_names`). That makes a repair easy to review.

### 2.14 Testing storage with temporary files (Lab 3)

**What the lab taught.** Lab 3's fixture example: "suppose we need a database for each test"; the fixture creates it before `yield` and cleans up after.

**How your part is tested.** The `store` fixture in `tests/conftest.py` creates a `Storage` in pytest's `tmp_path` (a fresh temporary folder per test), so tests never touch the real database. `tests/test_phase2_units.py` tests `compare_inspections` on a v1 and v2 page (it must find unchanged, changed and ambiguous elements), that a repair refuses to run without a decision for an ambiguous element, that a repair remaps IDs while keeping intent, and that the diff shows only changed lines.

## 3. The scope of this part

**You own:**

- **Storage** (`app/storage.py`): the database, its six tables, and every read and write.
- **Maintenance** (`app/maintenance.py`): comparing inspections, the four outcomes, and applying repairs safely.
- **Versioning** (`app/versioning.py`): text views and diffs of versions.
- **The data shapes** for suites, versions, telemetry and maintenance in `schemas.py`.
- **The routes** for rescan, repair (Gate 3), versions, diff, restore and telemetry, plus `record_model_call` in `main.py`.

**You do not own:**

- Running the inspection itself (Member 1): a rescan calls Member 1's `run_isolated_inspection`.
- Plans and their audit (Member 2), code generation and runs (Member 3). Your repair calls their code: it saves a plan version (Member 2's `save_plan_version`) and regenerates code (Member 3's `save_code_version`).

**Your routes:**

| Method and path | What it does | Codes |
|---|---|---|
| `POST /api/suites/{id}/rescan` | re-inspect the page and compare it with the plan's inspection | 200, 400, 409, 502 |
| `POST /api/suites/{id}/repairs/{report_id}/apply` | **Gate 3**: apply the approved repair | 200, 400, 404, 409 |
| `GET /api/suites/{id}/versions/{kind}` | list plan or code versions | 200, 400 |
| `GET /api/suites/{id}/versions/{kind}/diff?old=&new=` | unified diff of two versions | 200, 400, 404 |
| `POST /api/suites/{id}/versions/{kind}/{n}/restore` | copy an old version into a new one | 200, 400, 404 |
| `GET /api/telemetry`, `GET /api/telemetry/export` | model calls, tokens, times, averages | 200 |

**The journey of a repair:**

1. The plan was approved against inspection A (page v1). The developer ships page v2.
2. The tester clicks **Rescan** (optionally with a new URL). `rescan` runs a fresh inspection B and calls `compare_inspections(plan, A, B)`.
3. The UI shows "What changed": each element the plan uses, with its status, explanation, the top candidates with their match scores, and exactly which attributes changed (old to new).
4. For ambiguous or removed elements, the tester picks the right new element.
5. **Gate 3**: the tester clicks **Approve repair**. `apply_repair` remaps element IDs, checks intent is unchanged, saves a new approved plan version, regenerates the code keeping attribute names, and returns the affected cases.
6. The regenerated code is unapproved, so it needs Gate 2 again. The Rescan page offers one button that approves it and reruns only the affected cases.

## 4. The code for this part

### 4.1 Maintenance: `app/maintenance.py`

@@code app/maintenance.py@@

### 4.2 Versioning: `app/versioning.py`

@@code app/versioning.py@@

### 4.3 Storage: `app/storage.py`

@@code app/storage.py@@

### 4.4 Data shapes: `app/schemas.py` (telemetry, suites, versions, maintenance)

@@code app/schemas.py 145-221@@

@@code app/schemas.py 250-286@@

### 4.5 The routes: `app/main.py`

Recording model calls (used by Member 2's routes):

@@code app/main.py 122-150@@

Telemetry:

@@code app/main.py 265-280@@

Rescan, repair (Gate 3), versions, diff and restore:

@@code app/main.py 624-750@@

## 5. Explanation of the code

"L12" means line 12 of the file being discussed; "L12-18" means lines 12 to 18.

> **Lines that are not listed one by one.** Four kinds of line are explained here once instead of in every table: `from __future__ import annotations` (it only enables modern type hints, see section 2.0); comment banners such as `# ----` / `# 3. Collaborative test design` (they only divide a file into sections, and Python ignores comments); closing brackets and closing `"""` quotes (they end something the row above already explained); and short docstrings directly under a `def` (they describe the function in one sentence, which its row already says). Every other line is in a table below.

### 5.1 `app/maintenance.py`

<div class="eli5">This file is the detective. It holds the old photo next to the new one, scores how alike each pair of elements is, and writes a short, plain report for each element the tests rely on.</div>

#### Settings and helpers (L1-96)

| Lines | What they do |
|---|---|
| L1-12 | Docstring: the four outcomes, and the promise that matching is deterministic (no model call) so the evidence is exact and repeatable. |
| L16 | `normalize_expression` from Member 3's validator, to compare locator text reliably. |
| L17 | From Member 2's `plans.py`: the plan model, and the two helpers that find which elements a plan uses and which cases use an element. |
| L18-24 | The data shapes this file builds (section 5.4). |
| L26-36 | `COMPARED_FIELDS`: the attributes compared and their weights (section 2.2). |
| L37-38 | Position counts with weight 1.0, and "the same place" means the centre moved at most 60 pixels each way. |
| L39 | `MIN_SCORE = 0.30`: below this, a new element is not even a candidate. |
| L40 | `CLEAR_LEAD = 0.15`: the best candidate must beat the second by at least 15 points to count as a clear match. |
| L43 | `KIND_WORDS`: plain words for tags, so the tester reads "field" instead of "input". |
| L46-50 | `describe(el)`: a short plain description such as `"Log in" button`. It takes the best available text (label, placeholder, visible text, name or id), the kind word (checkboxes and radios are both called "checkbox"), and cuts the text to 40 characters. No text: just the kind. |
| L53-54 | `_same(a, b)`: equal ignoring case and surrounding spaces, so `"Log in "` and `"log in"` match. |
| L57-58 | `similarity(old, new)` returns the score (0 to 1) and the list of attributes that changed. |
| L59-60 | The filter (2.3): if the tag *and* the role both differ, they are not the same element. Score 0. |
| L62-63 | Running totals: weight matched, weight possible, and the changes found. |
| L64-65 | For each attribute and its weight, read the old and new values. `getattr(object, "name")` reads an attribute whose name is in a variable. |
| L66-67 | Empty on both: skip, it tells us nothing either way. |
| L68-72 | Add the weight to the total. If the values are the same, add it to *matched* too; otherwise record the change (field, old, new) as evidence. |
| L74-85 | If both elements have a position: compare their **centres** (x plus half the width, y plus half the height). Within 60 px both ways counts as a match; otherwise record a `position` change showing both positions rounded to whole pixels (`:.0f`). |
| L86 | The score is matched divided by total; if nothing could be compared (total 0), the score is 0. |
| L89-96 | `_find_by_old_locator(expression, new)`: where does the test's old locator land on the new page? Look through every candidate locator of every new element for the same normalised expression; return that element and its match count, or `None` if it is not there at all. |

#### Comparing two inspections (L99-184)

| Lines | What they do |
|---|---|
| L99-102 | `compare_inspections(plan, old, new)` returns one `ElementChange` per element the plan uses, and the IDs of new elements the plan does not use. |
| L103-105 | An ID-to-element map of the old page; the change list; the set of new elements already "claimed" by an old one. |
| L107-110 | For each element the plan uses, in sorted order (stable output), find it on the old page; skip it if it is missing. |
| L111 | The test's old locator expression, or empty text. |
| L112 | Which cases use this element, so the tester knows what a change affects. |
| L114-121 | Score every new element against the old one. Keep those at or above `MIN_SCORE` as `MatchCandidate`s: element, score rounded to 2 decimals, plain description, the attribute changes, and the new element's locator. |
| L122-123 | Sort best first (`reverse=True`) and keep the top 3: Lab 6's top-K. |
| L125-126 | `base`: the fields every outcome shares (old ID, description, old locator, candidates, affected cases), kept in one dictionary to avoid repeating them. |
| L128-130 | Where does the old locator land now? And which candidates are "top" (within 15 points of the best)? |
| L131-137 | **Unchanged**: the old locator still finds exactly one element, and that element is among the top matches. Record it, mark that element claimed, and move on to the next element (`continue`). `**base` unpacks the shared fields into the call. |
| L139-145 | Otherwise, one plain sentence saying how the test broke: it finds nothing, it finds several elements, or it finds a different element. This uses Python's `a if condition else b` expression, chained twice. |
| L147-153 | **Removed**: no candidates at all. The tester must decide. |
| L155-158 | The best candidate, the runner-up's score (0 if there is none), whether the lead is clear, and whether the best one has a unique locator. |
| L160-170 | **Changed**: a clear winner with a unique locator. Propose it, with an explanation such as "It most likely became the "Sign in" button (41% match)", adding "the next best is N%" only when there is a runner-up. Mark it claimed. |
| L172-176 | Otherwise it is **ambiguous**. The reason is either "N elements look equally likely" (count the candidates within 15 points of the best), or that the best one "cannot be found uniquely". |
| L177-180 | Record it with no proposal. `reason[0].upper() + reason[1:]` capitalises the first letter. The sentence ends "so the assistant will not guess. Pick the right one below." |
| L182-184 | Every new element that no old element claimed or was proposed is listed as *new on the page*. `\|` joins two sets. Return both lists. |

#### Applying a repair (L187-236)

| Lines | What they do |
|---|---|
| L187-188 | `RepairError`: a repair cannot be applied. `main.py` turns it into a 400. |
| L191-201 | `apply_repairs(plan, changes, decisions, new)`: returns a new plan whose element IDs point at the new page. The docstring states the rule: only element references change. |
| L202-203 | The new page's element IDs, and the old-to-new mapping to fill in. |
| L204-205 | For each change, the chosen new element is the tester's decision if they made one, otherwise the proposal. |
| L206-209 | No choice for an ambiguous or removed element: refuse, naming the element. |
| L210-211 | The chosen element must exist on the new page. |
| L212 | Record the mapping. |
| L214 | `model_copy(deep=True)`: a full independent copy of the plan, so the original is untouched. |
| L215-220 | Replace every step's element ID, and every element expectation's element ID, with its new ID (unchanged if not in the mapping). |
| L222-224 | The intent check (2.7): if anything other than element IDs changed, refuse. Otherwise return the repaired plan. |
| L227-236 | `intent_signature(plan)`: for each case, its ID, the list of (action, value) for its steps, and the list of (kind, value, basis) for its expected results. Element IDs are deliberately left out. Two plans with the same signature test the same things. |

### 5.2 `app/versioning.py`

| Lines | What they do |
|---|---|
| L1 | Docstring. |
| L5 | `difflib`: Python's built-in comparison tool. |
| L6-8 | `json`, and the version model. |
| L11-12 | `code_files(version)`: a code version's content is JSON `{"files": {...}}`; return the files dictionary. Used all over `main.py`. |
| L15-16 | `version_text(version)`: one block of text per version, for diffing. |
| L17-18 | A plan: re-format its JSON with indentation, so each field is on its own line and a diff shows exactly which field changed. |
| L19-24 | Code: every non-empty file, in sorted order, each with a header line `# ===== pages/x.py =====`, joined together. |
| L27-35 | `diff_versions(old, new)`: `difflib.unified_diff` compares the two texts line by line (`keepends=True` keeps the line endings) and labels them `plan v2` and `plan v3`. The result is joined into one string. |

### 5.3 `app/storage.py`

<div class="eli5">This file is the librarian. It knows which shelf (table) each kind of record goes on, files every new record, finds records again, and never lets anyone write directly on the shelf labels.</div>

#### Set-up and tables (L1-150)

| Lines | What they do |
|---|---|
| L1-10 | Docstring: the six tables. |
| L14-20 | Imports: `hashlib` (fingerprints), `json`, `sqlite3`, `Path`, `uuid` (random IDs), `datetime`/`timezone`. |
| L22-33 | The data shapes stored and returned. |
| L36-37 | `utc_now()`: the current time in UTC, as ISO text such as `2026-12-14T10:00:00+00:00`. ISO text sorts correctly as plain text, so `ORDER BY created_at` works. |
| L40-41 | `new_id(prefix)`: `suite_` plus 12 random hex characters. The same format `main.check_id` accepts. |
| L44-45 | The `Storage` class. "No ORM": we write plain SQL, so every query is visible. |
| L47-50 | The constructor remembers the database path, creates the `storage` folder if needed, and creates the tables. |
| L52-55 | `_connect()`: open a connection. `row_factory = sqlite3.Row` lets us read columns by name (`row["page_title"]`) instead of by position. |
| L57-59 | `_init_db()`: run one SQL script. `with self._connect() as conn:` *commits* the changes at the end of the block (or rolls back on an error). |
| L61-75 | Table `inspections`: one row per inspection. `TEXT PRIMARY KEY` is the unique ID; `NOT NULL` means "must have a value"; the element list is stored as JSON in `elements_json`. SQLite has no true/false type, so `visible_only` is an `INTEGER` 0 or 1. |
| L77-98 | Table `llm_calls`: one row per model call, with every telemetry field (2.8), the request fingerprint, the reply as JSON, and the unverified element IDs. `FOREIGN KEY` records that `inspection_id` refers to an inspection. |
| L100-103 | Two *indexes*: like a book's index, they make lookups by fingerprint and by page URL fast, newest first. |
| L105-113 | Table `suites`. |
| L115-128 | Table `artifact_versions`: every version of every plan and every piece of code. `UNIQUE (suite_id, kind, number)` means a suite can never have two "plan v3". `based_on` and `approved_at` may be empty (no `NOT NULL`). |
| L130-135 | Table `test_runs`: the whole run stored as JSON. |
| L137-142 | Table `maintenance_reports`: the whole report stored as JSON. |
| L145-150 | A small *migration*: databases created in Phase 1 have no `purpose` column. `PRAGMA table_info` lists the columns; if `purpose` is missing, add it with the default `'analysis'`. Old data keeps working. |

#### Phase 1 records: inspections and model calls (L152-416)

| Lines | What they do |
|---|---|
| L152-160 | `compute_request_hash(...)`: a `@staticmethod` making the analysis fingerprint. |
| L161-170 | Build a *canonical* JSON text: selected IDs de-duplicated and sorted, goal and notes trimmed, keys sorted (`sort_keys=True`). The same question always gives exactly the same text, whatever order the elements were clicked in. |
| L171 | SHA-256 of that text, as hex. Any change to the question gives a completely different fingerprint. |
| L173-176 | `save_inspection`: turn the elements into JSON. |
| L177-202 | `INSERT` the row. The SQL has one `?` per column, and the values are passed as a separate tuple (2.11). `1 if ... else 0` stores the true/false value. |
| L204-210 | `get_inspection`: `SELECT` one row by ID with `?`; `fetchone()` returns it, or `None`. |
| L212-228 | Turn the JSON back into `ObservedElement`s (checked by Pydantic) and build the `InspectionRecord`. `bool(...)` turns 0/1 back into false/true. |
| L230-242 | `list_inspections(limit=30)`: the 30 newest. Only the columns needed for the list are selected. |
| L244-260 | Build an `InspectionSummary` for each, counting the elements. |
| L262-275 | `find_cached_analysis(fingerprint)`: the newest *fresh* (not reused) *analysis* call with this fingerprint. |
| L276-281 | None: `None`. Otherwise rebuild the analysis and its telemetry, and return both. |
| L283-292 | `save_llm_call(...)`: the reply may be a Pydantic object (an analysis) or a dictionary (a plan); `hasattr(x, "model_dump")` tells which. |
| L293 | Turn it into a dictionary either way. |
| L294-327 | `INSERT` the call: 20 columns, 20 `?`, 20 values. Lists are stored as JSON text. |
| L329-338 | `list_llm_calls(limit=50)`: the 50 newest calls. |
| L340-351 | For each, the telemetry plus the question and the answer, for the Model usage page and its export. |
| L353-354 | `get_latency_averages(source_url=None)`: the averages (2.8). |
| L355-364 | Session-wide, in one query: `COUNT(*)` counts all calls; `SUM(CASE WHEN is_reused = 0 THEN 1 ELSE 0 END)` counts fresh ones; `AVG(CASE WHEN is_reused = 0 THEN model_response_ms END)` averages only fresh calls (for reused rows the `CASE` gives `NULL`, which `AVG` ignores). |
| L366-379 | The same for one page, filtered with `WHERE source_url = ?`, if a URL was given. |
| L381-396 | Build `LatencyAverages`. `or 0` handles an empty table (where `SUM` gives `NULL`). Averages are rounded to one decimal place, or `None` when there are no fresh calls, so the UI can say "no data" instead of showing 0 ms. |
| L398-416 | `_row_to_telemetry(row)`: turn a database row back into an `LLMCallTelemetry`. |

#### Phase 2 records: suites, versions, runs and reports (L422-580)

| Lines | What they do |
|---|---|
| L422-433 | `create_suite(...)`: build a `Suite` with a new ID and the current time. |
| L434-440 | `INSERT` it (7 columns, 7 `?`) and return it. |
| L442-445 | `get_suite`: one suite, or `None`. `Suite(**dict(row))` turns the row into a dictionary, then into named arguments. |
| L447-450 | `list_suites`: all suites, newest first. |
| L452-454 | `update_suite(suite_id, **fields)`: change simple text fields. Only four field names are allowed. |
| L455-457 | Any other field name raises an error. |
| L458-460 | One `UPDATE` per field. This is the only query that builds SQL text with an f-string, and the comment explains why it is safe: `key` comes from the fixed allow-list, never from the request; the *value* still goes through `?`. |
| L466-476 | `add_version(...)`: append a new version. Numbers count up per suite and kind. |
| L477-482 | Find the highest existing number for this suite and kind. `COALESCE(MAX(number), 0)` means "the maximum, or 0 if there are none yet". |
| L483-495 | Build the version: number = last + 1, `approved_at=None` (every new version starts unapproved), created now. |
| L496-501 | `INSERT` it and return it. The reading and inserting happen on one connection, so the number and the row are written together. |
| L503-509 | `list_versions`: every version of one kind, oldest first. |
| L511-525 | `get_version(suite, kind, number=None)`: with no number, the latest (`ORDER BY number DESC LIMIT 1`); otherwise that exact number. |
| L527-534 | `approve_version`: set `approved_at` to now on exactly one version, and return it. This is the one field of a version that ever changes; content never does. |
| L540-545 | `save_run`: store a run as JSON (`model_dump_json()`). |
| L547-553 | `list_runs`: a suite's runs, newest first, each checked by Pydantic (`model_validate_json`). |
| L555-558 | `get_run`: one run, or `None`. |
| L560-565 | `save_report`: `INSERT OR REPLACE` stores a report, or overwrites it when it is saved again with `applied_at` filled in. |
| L567-572 | `get_report`: one report, or `None`. |
| L574-580 | `list_reports`: a suite's reports, newest first. |

### 5.4 `app/schemas.py`: your data shapes

| Lines | What they do |
|---|---|
| L145-162 | `LLMCallTelemetry`: one model call: ID, purpose, which inspection and page, when, the configured model and the version that answered, the three token counts and their source, model time, browser time (kept separate), whether it was reused, and any unverified element IDs. |
| L165-173 | `LatencyAverages`: counts and average model time for the session and for one page. The averages may be `None` (no fresh calls yet). |
| L176-181 | `AnalyzeResponse`: what Member 2's analyze route returns: the analysis, its telemetry and the averages. |
| L189-198 | `Suite`: a group of test cases for one page. `baseline_inspection_id` is the inspection the current plan is grounded in; a repair or restore moves it. |
| L201-219 | `ArtifactVersion`: one version of a plan or of code. The docstring states the rule: never edited in place; every change appends a new version. `kind` is only `"plan"` or `"code"`. `content` is JSON text. `source` records where it came from. `based_on`: for code, the plan version it was generated from. `approved_at`: when it passed its gate, or `None`. |
| L250-253 | `AttributeChange`: one piece of evidence: which field, old value, new value. |
| L256-261 | `MatchCandidate`: one possible new element: its ID, score, plain description, the attribute changes, and its locator. |
| L264-274 | `ElementChange`: what happened to one element the plan uses: old ID, description and locator, the status (one of four words), the plain explanation, the proposed new element (empty when the tester must choose), the top candidates, and the affected cases. |
| L277-286 | `MaintenanceReport`: one rescan: which suite, old and new inspections, which plan version it compared, when, the changes, the elements that are new on the page, and when the repair was applied (`None` until then). |

### 5.5 `app/main.py`: your routes

#### Recording model calls (L122-150)

| Lines | What they do |
|---|---|
| L122-125 | `record_model_call(purpose, inspection, response, request_summary, reply)`: Member 2's design and revision routes call this after every fresh model call. |
| L126-141 | Build the telemetry from the response: new call ID, purpose, page, now, model, version, tokens and their source, model time, the inspection's browser time, `is_reused=False`. |
| L142-149 | Save it. Plans are never reused from a cache, so the fingerprint is just a fresh random ID; the summary is cut to 500 characters. |
| L150 | Return the telemetry. |

#### Telemetry (L265-280)

| Lines | What they do |
|---|---|
| L265-271 | `GET /api/telemetry?source_url=...`: the public settings, the averages (for one page if a URL is given) and the recent calls. The Model usage page shows this. |
| L274-280 | `GET /api/telemetry/export`: the same data as a downloadable JSON file, as evidence for the brief's feasibility and visibility requirement. |

#### Rescan, repair, versions (L624-750)

| Lines | What they do |
|---|---|
| L628-629 | `RescanRequest`: an optional new URL; empty means the same URL. |
| L632-633 | `ApplyRepairRequest`: the tester's decisions, mapping old element ID to new element ID. |
| L636-639 | `POST .../rescan`. |
| L640-642 | A rescan compares against the **approved** plan; no approved plan is **409**. |
| L643 | The old inspection, the one the approved plan is grounded in. |
| L644-652 | Run a fresh inspection (Member 1) with the same scope and visibility settings, so the comparison is fair. A bad URL is **400**; a browser failure is **502**. |
| L653 | Save the new inspection. |
| L655 | Compare. |
| L656-661 | Build and save the maintenance report. |
| L662 | Return the suite state, which now includes the report. |
| L665-668 | `POST .../repairs/{report_id}/apply`: **Gate 3**. |
| L669-672 | The report must exist and belong to this suite (**404**). |
| L673-674 | It must not have been applied already (**409**). |
| L675-677 | The plan must not have changed since the rescan (**409**), because the report's analysis is about that exact plan version. |
| L679-684 | Load the new inspection and the current plan, and apply the repair. A missing decision or unknown element is **400**. |
| L686-691 | Keep the page-object names: read the current code's names (`attribute_names_in_code`, Member 3), work out each old element's new ID, and build `keep_names` (new ID to old name). The regenerated code then differs only in locators. |
| L693 | The elements that actually changed (not `unchanged`). |
| L694-697 | Save the repaired plan as a new version, source `repair`, grounded in the **new** inspection, with a note naming the report and elements. |
| L698-699 | Approve it straight away. The comment explains why that is safe: the intent check proved the tests are unchanged, and the tester has just approved this repair at Gate 3. |
| L700 | Regenerate the code from the repaired plan, keeping the names (Member 3). The code is a new, **unapproved** version, so it goes through Gate 2 again. |
| L701 | The suite's baseline is now the new inspection. |
| L703-704 | Mark the report applied and save it. |
| L705-707 | Return the suite state plus the affected cases, which the Rescan page uses for its "approve code and rerun affected tests" button (2.6). |
| L714-717 | `check_kind`: only `plan` or `code` (**400** otherwise). |
| L720-723 | `GET .../versions/{kind}`: list versions, without their bulky content. |
| L726-733 | `GET .../versions/{kind}/diff?old=2&new=3`: load both (**404** if either is missing) and return the unified diff. `old` and `new` come from the query string; FastAPI turns them into integers because the function says `int`. |
| L736-739 | `POST .../versions/{kind}/{number}/restore`, with a docstring stating the rule: a restore copies into a **new** version, and the copy must pass its gate again. |
| L740-743 | Load the old version (**404** if missing). |
| L744-747 | Add a new version with the old content, source `restore`, a note, and the old version's `based_on`. |
| L748-749 | Restoring a plan also moves the suite's baseline back to that plan's inspection. |
| L750 | Return the suite state. |

### 5.6 Questions you should be able to answer

1. **What are the four outcomes of a rescan?** Unchanged, changed (a clear match: a repair is proposed), ambiguous (the tester picks), removed (the tester decides).
2. **Why not let the model match elements?** Deterministic matching gives exact, repeatable evidence (which attribute changed, old to new) that the tester can check. A model's guess cannot be checked the same way.
3. **What makes a match "clear"?** The best candidate must beat the runner-up by 15 points and have a unique locator. Otherwise the assistant does not guess.
4. **How does a repair avoid changing what a test proves?** Only element IDs are remapped, and `intent_signature` must be identical before and after, or the repair is refused.
5. **Why does restore create a new version?** History is never rewritten, so every state stays auditable. The restored copy is unapproved and must pass its gate again.
6. **Why average only fresh calls?** Reused answers take 0 ms of model time and would make the average look faster than the model really is.
7. **How is SQL injection prevented?** Every value goes through a `?` placeholder; the one query built from text only uses column names from a fixed allow-list.
