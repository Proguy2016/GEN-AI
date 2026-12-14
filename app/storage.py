"""SQLite persistence (built-in sqlite3, no ORM).

Tables:
- inspections        page snapshots from the isolated browser runner
- llm_calls          every model call with tokens, response time and fresh/reused flag
- suites             a test suite for one page plus the tester's requirements
- artifact_versions  every version of a test plan or of the generated code
- test_runs          results of each approved execution
- maintenance_reports  rescan comparisons and proposed locator repairs
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

import uuid
from datetime import datetime, timezone

from app.schemas import (
    ArtifactVersion,
    GroundedAnalysis,
    InspectionRecord,
    InspectionSummary,
    LatencyAverages,
    LLMCallTelemetry,
    MaintenanceReport,
    ObservedElement,
    Suite,
    TestRunRecord,
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class Storage:
    """Thin, transparent sqlite3 store (no ORM magic) designed for Phase 1 & Phase 2."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS inspections (
                    inspection_id TEXT PRIMARY KEY,
                    source_url TEXT NOT NULL,
                    final_url TEXT NOT NULL,
                    page_title TEXT NOT NULL,
                    scope_selector TEXT NOT NULL,
                    visible_only INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    browser_duration_ms INTEGER NOT NULL,
                    screenshot_width INTEGER NOT NULL,
                    screenshot_height INTEGER NOT NULL,
                    screenshot_relpath TEXT NOT NULL,
                    total_matched_elements INTEGER NOT NULL,
                    elements_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS llm_calls (
                    call_id TEXT PRIMARY KEY,
                    inspection_id TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    selected_ids_json TEXT NOT NULL,
                    testing_goal TEXT NOT NULL,
                    notes TEXT NOT NULL,
                    configured_model TEXT NOT NULL,
                    model_version TEXT NOT NULL,
                    prompt_tokens INTEGER NOT NULL,
                    output_tokens INTEGER NOT NULL,
                    total_tokens INTEGER NOT NULL,
                    token_source TEXT NOT NULL,
                    model_response_ms INTEGER NOT NULL,
                    browser_duration_ms INTEGER NOT NULL,
                    is_reused INTEGER NOT NULL,
                    analysis_json TEXT NOT NULL,
                    unverified_ids_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (inspection_id) REFERENCES inspections (inspection_id)
                );

                CREATE INDEX IF NOT EXISTS idx_llm_calls_hash
                    ON llm_calls (request_hash, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_llm_calls_url
                    ON llm_calls (source_url, created_at DESC);

                CREATE TABLE IF NOT EXISTS suites (
                    suite_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    baseline_inspection_id TEXT NOT NULL,
                    testing_goal TEXT NOT NULL,
                    requirements_text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS artifact_versions (
                    version_id TEXT PRIMARY KEY,
                    suite_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    number INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    source TEXT NOT NULL,
                    note TEXT NOT NULL,
                    inspection_id TEXT NOT NULL,
                    based_on INTEGER,
                    approved_at TEXT,
                    created_at TEXT NOT NULL,
                    UNIQUE (suite_id, kind, number)
                );

                CREATE TABLE IF NOT EXISTS test_runs (
                    run_id TEXT PRIMARY KEY,
                    suite_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    record_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS maintenance_reports (
                    report_id TEXT PRIMARY KEY,
                    suite_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    report_json TEXT NOT NULL
                );
                """
            )
            # Phase 1 databases have no "purpose" column yet: add it once.
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(llm_calls)")}
            if "purpose" not in columns:
                conn.execute(
                    "ALTER TABLE llm_calls ADD COLUMN purpose TEXT NOT NULL DEFAULT 'analysis'"
                )

    @staticmethod
    def compute_request_hash(
        inspection_id: str,
        selected_element_ids: list[str],
        testing_goal: str,
        notes: str,
        configured_model: str,
    ) -> str:
        """Deterministic key used to detect identical analysis requests for reuse."""
        canonical = json.dumps(
            {
                "inspection_id": inspection_id,
                "selected_element_ids": sorted(set(selected_element_ids)),
                "testing_goal": testing_goal.strip(),
                "notes": notes.strip(),
                "configured_model": configured_model,
            },
            sort_keys=True,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def save_inspection(self, record: InspectionRecord) -> None:
        elements_json = json.dumps(
            [el.model_dump() for el in record.elements], ensure_ascii=False
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO inspections (
                    inspection_id, source_url, final_url, page_title,
                    scope_selector, visible_only, created_at, browser_duration_ms,
                    screenshot_width, screenshot_height, screenshot_relpath,
                    total_matched_elements, elements_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.inspection_id,
                    record.source_url,
                    record.final_url,
                    record.page_title,
                    record.scope_selector,
                    1 if record.visible_only else 0,
                    record.created_at,
                    record.browser_duration_ms,
                    record.screenshot_width,
                    record.screenshot_height,
                    record.screenshot_relpath,
                    record.total_matched_elements,
                    elements_json,
                ),
            )

    def get_inspection(self, inspection_id: str) -> InspectionRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM inspections WHERE inspection_id = ?", (inspection_id,)
            ).fetchone()
        if row is None:
            return None

        raw_elements = json.loads(row["elements_json"])
        elements = [ObservedElement.model_validate(item) for item in raw_elements]
        return InspectionRecord(
            inspection_id=row["inspection_id"],
            source_url=row["source_url"],
            final_url=row["final_url"],
            page_title=row["page_title"],
            scope_selector=row["scope_selector"],
            visible_only=bool(row["visible_only"]),
            created_at=row["created_at"],
            browser_duration_ms=row["browser_duration_ms"],
            screenshot_width=row["screenshot_width"],
            screenshot_height=row["screenshot_height"],
            screenshot_relpath=row["screenshot_relpath"],
            total_matched_elements=row["total_matched_elements"],
            elements=elements,
        )

    def list_inspections(self, limit: int = 30) -> list[InspectionSummary]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT inspection_id, source_url, final_url, page_title,
                       scope_selector, visible_only, browser_duration_ms,
                       created_at, elements_json
                FROM inspections
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        summaries: list[InspectionSummary] = []
        for row in rows:
            el_count = len(json.loads(row["elements_json"]))
            summaries.append(
                InspectionSummary(
                    inspection_id=row["inspection_id"],
                    source_url=row["source_url"],
                    final_url=row["final_url"],
                    page_title=row["page_title"],
                    scope_selector=row["scope_selector"],
                    visible_only=bool(row["visible_only"]),
                    element_count=el_count,
                    browser_duration_ms=row["browser_duration_ms"],
                    created_at=row["created_at"],
                )
            )
        return summaries

    def find_cached_analysis(
        self, request_hash: str
    ) -> tuple[GroundedAnalysis, LLMCallTelemetry] | None:
        """Find the latest fresh LLM call matching this exact inspection + selection + goal."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM llm_calls
                WHERE request_hash = ? AND is_reused = 0 AND purpose = 'analysis'
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (request_hash,),
            ).fetchone()
        if row is None:
            return None

        analysis = GroundedAnalysis.model_validate(json.loads(row["analysis_json"]))
        telemetry = self._row_to_telemetry(row)
        return analysis, telemetry

    def save_llm_call(
        self,
        telemetry: LLMCallTelemetry,
        request_hash: str,
        selected_element_ids: list[str],
        testing_goal: str,
        notes: str,
        analysis: GroundedAnalysis | dict,
    ) -> None:
        """Store one model call. analysis may be any JSON-able reply (plans use dicts)."""
        reply = analysis.model_dump() if hasattr(analysis, "model_dump") else analysis
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO llm_calls (
                    call_id, purpose, inspection_id, source_url, request_hash,
                    selected_ids_json, testing_goal, notes, configured_model,
                    model_version, prompt_tokens, output_tokens, total_tokens,
                    token_source, model_response_ms, browser_duration_ms,
                    is_reused, analysis_json, unverified_ids_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    telemetry.call_id,
                    telemetry.purpose,
                    telemetry.inspection_id,
                    telemetry.source_url,
                    request_hash,
                    json.dumps(selected_element_ids),
                    testing_goal,
                    notes,
                    telemetry.configured_model,
                    telemetry.model_version,
                    telemetry.prompt_tokens,
                    telemetry.output_tokens,
                    telemetry.total_tokens,
                    telemetry.token_source,
                    telemetry.model_response_ms,
                    telemetry.browser_duration_ms,
                    1 if telemetry.is_reused else 0,
                    json.dumps(reply, ensure_ascii=False),
                    json.dumps(telemetry.unverified_element_ids),
                    telemetry.created_at,
                ),
            )

    def list_llm_calls(self, limit: int = 50) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM llm_calls
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        results = []
        for row in rows:
            results.append(
                {
                    "telemetry": self._row_to_telemetry(row).model_dump(),
                    "selected_element_ids": json.loads(row["selected_ids_json"]),
                    "testing_goal": row["testing_goal"],
                    "notes": row["notes"],
                    "analysis": json.loads(row["analysis_json"]),
                }
            )
        return results

    def get_latency_averages(self, source_url: str | None = None) -> LatencyAverages:
        """Compute average model response time across fresh calls (session & per-page)."""
        with self._connect() as conn:
            s_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_calls,
                    SUM(CASE WHEN is_reused = 0 THEN 1 ELSE 0 END) AS fresh_calls,
                    AVG(CASE WHEN is_reused = 0 THEN model_response_ms END) AS avg_ms
                FROM llm_calls
                """
            ).fetchone()

            if source_url:
                p_row = conn.execute(
                    """
                    SELECT
                        COUNT(*) AS total_calls,
                        SUM(CASE WHEN is_reused = 0 THEN 1 ELSE 0 END) AS fresh_calls,
                        AVG(CASE WHEN is_reused = 0 THEN model_response_ms END) AS avg_ms
                    FROM llm_calls
                    WHERE source_url = ?
                    """,
                    (source_url,),
                ).fetchone()
            else:
                p_row = None

        return LatencyAverages(
            session_fresh_calls=int(s_row["fresh_calls"] or 0),
            session_total_calls=int(s_row["total_calls"] or 0),
            session_avg_model_ms=(
                round(float(s_row["avg_ms"]), 1)
                if s_row["avg_ms"] is not None
                else None
            ),
            page_fresh_calls=int(p_row["fresh_calls"] or 0) if p_row else 0,
            page_total_calls=int(p_row["total_calls"] or 0) if p_row else 0,
            page_avg_model_ms=(
                round(float(p_row["avg_ms"]), 1)
                if p_row and p_row["avg_ms"] is not None
                else None
            ),
        )

    @staticmethod
    def _row_to_telemetry(row: sqlite3.Row) -> LLMCallTelemetry:
        return LLMCallTelemetry(
            call_id=row["call_id"],
            purpose=row["purpose"],
            inspection_id=row["inspection_id"],
            source_url=row["source_url"],
            created_at=row["created_at"],
            configured_model=row["configured_model"],
            model_version=row["model_version"],
            prompt_tokens=row["prompt_tokens"],
            output_tokens=row["output_tokens"],
            total_tokens=row["total_tokens"],
            token_source=row["token_source"],
            model_response_ms=row["model_response_ms"],
            browser_duration_ms=row["browser_duration_ms"],
            is_reused=bool(row["is_reused"]),
            unverified_element_ids=json.loads(row["unverified_ids_json"]),
        )

    # ------------------------------------------------------------------
    # Phase 2: suites
    # ------------------------------------------------------------------

    def create_suite(
        self, name: str, source_url: str, inspection_id: str, testing_goal: str, requirements_text: str
    ) -> Suite:
        suite = Suite(
            suite_id=new_id("suite"),
            name=name,
            source_url=source_url,
            baseline_inspection_id=inspection_id,
            testing_goal=testing_goal,
            requirements_text=requirements_text,
            created_at=utc_now(),
        )
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO suites VALUES (?, ?, ?, ?, ?, ?, ?)",
                (suite.suite_id, suite.name, suite.source_url, suite.baseline_inspection_id,
                 suite.testing_goal, suite.requirements_text, suite.created_at),
            )
        return suite

    def get_suite(self, suite_id: str) -> Suite | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM suites WHERE suite_id = ?", (suite_id,)).fetchone()
        return Suite(**dict(row)) if row else None

    def list_suites(self) -> list[Suite]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM suites ORDER BY created_at DESC").fetchall()
        return [Suite(**dict(row)) for row in rows]

    def update_suite(self, suite_id: str, **fields: str) -> None:
        """Update simple text fields (requirements, goal, baseline inspection)."""
        allowed = {"name", "testing_goal", "requirements_text", "baseline_inspection_id"}
        for key, value in fields.items():
            if key not in allowed:
                raise ValueError(f"Cannot update suite field '{key}'")
            with self._connect() as conn:
                # key comes from the fixed allow-list above, never from the request.
                conn.execute(f"UPDATE suites SET {key} = ? WHERE suite_id = ?", (value, suite_id))

    # ------------------------------------------------------------------
    # Phase 2: versioned artifacts (test plans and generated code)
    # ------------------------------------------------------------------

    def add_version(
        self,
        suite_id: str,
        kind: str,
        content: str,
        source: str,
        inspection_id: str,
        note: str = "",
        based_on: int | None = None,
    ) -> ArtifactVersion:
        """Append a new version; numbers count up per suite and kind (1, 2, 3...)."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(number), 0) AS last FROM artifact_versions "
                "WHERE suite_id = ? AND kind = ?",
                (suite_id, kind),
            ).fetchone()
            version = ArtifactVersion(
                version_id=new_id("ver"),
                suite_id=suite_id,
                kind=kind,
                number=int(row["last"]) + 1,
                content=content,
                source=source,
                note=note,
                inspection_id=inspection_id,
                based_on=based_on,
                approved_at=None,
                created_at=utc_now(),
            )
            conn.execute(
                "INSERT INTO artifact_versions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (version.version_id, suite_id, kind, version.number, content, source, note,
                 inspection_id, based_on, None, version.created_at),
            )
        return version

    def list_versions(self, suite_id: str, kind: str) -> list[ArtifactVersion]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM artifact_versions WHERE suite_id = ? AND kind = ? ORDER BY number",
                (suite_id, kind),
            ).fetchall()
        return [ArtifactVersion(**dict(row)) for row in rows]

    def get_version(self, suite_id: str, kind: str, number: int | None = None) -> ArtifactVersion | None:
        """Return one version, or the latest one when number is None."""
        with self._connect() as conn:
            if number is None:
                row = conn.execute(
                    "SELECT * FROM artifact_versions WHERE suite_id = ? AND kind = ? "
                    "ORDER BY number DESC LIMIT 1",
                    (suite_id, kind),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM artifact_versions WHERE suite_id = ? AND kind = ? AND number = ?",
                    (suite_id, kind, number),
                ).fetchone()
        return ArtifactVersion(**dict(row)) if row else None

    def approve_version(self, suite_id: str, kind: str, number: int) -> ArtifactVersion | None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE artifact_versions SET approved_at = ? "
                "WHERE suite_id = ? AND kind = ? AND number = ?",
                (utc_now(), suite_id, kind, number),
            )
        return self.get_version(suite_id, kind, number)

    # ------------------------------------------------------------------
    # Phase 2: test runs and maintenance reports (stored as JSON documents)
    # ------------------------------------------------------------------

    def save_run(self, run: TestRunRecord) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO test_runs VALUES (?, ?, ?, ?)",
                (run.run_id, run.suite_id, run.created_at, run.model_dump_json()),
            )

    def list_runs(self, suite_id: str) -> list[TestRunRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT record_json FROM test_runs WHERE suite_id = ? ORDER BY created_at DESC",
                (suite_id,),
            ).fetchall()
        return [TestRunRecord.model_validate_json(row["record_json"]) for row in rows]

    def get_run(self, run_id: str) -> TestRunRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT record_json FROM test_runs WHERE run_id = ?", (run_id,)).fetchone()
        return TestRunRecord.model_validate_json(row["record_json"]) if row else None

    def save_report(self, report: MaintenanceReport) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO maintenance_reports VALUES (?, ?, ?, ?)",
                (report.report_id, report.suite_id, report.created_at, report.model_dump_json()),
            )

    def get_report(self, report_id: str) -> MaintenanceReport | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT report_json FROM maintenance_reports WHERE report_id = ?", (report_id,)
            ).fetchone()
        return MaintenanceReport.model_validate_json(row["report_json"]) if row else None

    def list_reports(self, suite_id: str) -> list[MaintenanceReport]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT report_json FROM maintenance_reports WHERE suite_id = ? ORDER BY created_at DESC",
                (suite_id,),
            ).fetchall()
        return [MaintenanceReport.model_validate_json(row["report_json"]) for row in rows]
