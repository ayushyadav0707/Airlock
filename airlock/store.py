"""Transactional private storage, durable jobs and an append-only audit history."""

from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import threading
import time
import uuid
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from typing import Callable, Iterator

from airlock.config import EXPOSURE_POLICY_VERSION, Settings
from airlock.domain import TRANSITIONS, Outcome, Scenario, State, WorkflowError
from airlock.schema import (
    CURRENT_SCHEMA,
    EVIDENCE_SCHEMA,
    GUARDS,
    HISTORY_SCHEMA,
    LAYER2_SCHEMA,
    MigrationRequired,
    execute_script,
    image_pilot_history_schema,
    image_pilot_routing_schema_ready,
    upgrade_appeals,
)
from airlock.storage_paths import validate_data_directory

SCHEMA = """
CREATE TABLE IF NOT EXISTS allowed_transitions (old TEXT, new TEXT, PRIMARY KEY(old,new));
CREATE TABLE IF NOT EXISTS submissions (
 id TEXT PRIMARY KEY, owner TEXT NOT NULL, state TEXT NOT NULL,
 media BLOB NOT NULL, media_sha256 TEXT NOT NULL, scenario TEXT NOT NULL,
 upload_key TEXT NOT NULL, fingerprint TEXT NOT NULL,
 policy_version TEXT NOT NULL, model_version TEXT NOT NULL, config_sha256 TEXT NOT NULL,
 created_at REAL NOT NULL, published_at REAL,
 UNIQUE(owner, upload_key)
);
CREATE TABLE IF NOT EXISTS jobs (
 id INTEGER PRIMARY KEY AUTOINCREMENT, submission_id TEXT NOT NULL UNIQUE REFERENCES submissions(id),
 job_key TEXT NOT NULL UNIQUE, status TEXT NOT NULL CHECK(status IN ('pending','running','done')),
 lease_token TEXT, lease_until REAL
);
CREATE TABLE IF NOT EXISTS decisions (
 submission_id TEXT PRIMARY KEY REFERENCES submissions(id), target TEXT NOT NULL,
 reason TEXT NOT NULL, simulated_score REAL, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
 id INTEGER PRIMARY KEY AUTOINCREMENT, submission_id TEXT NOT NULL REFERENCES submissions(id),
 event TEXT NOT NULL, from_state TEXT, to_state TEXT NOT NULL, reason_codes TEXT NOT NULL,
 actor TEXT NOT NULL, policy_version TEXT NOT NULL, model_version TEXT NOT NULL,
 config_sha256 TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TRIGGER IF NOT EXISTS audit_no_replace BEFORE INSERT ON audit_log
 WHEN EXISTS (SELECT 1 FROM audit_log WHERE id=NEW.id)
 BEGIN SELECT RAISE(ABORT, 'audit log is append only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
 BEGIN SELECT RAISE(ABORT, 'audit log is append only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
 BEGIN SELECT RAISE(ABORT, 'audit log is append only'); END;
CREATE TRIGGER IF NOT EXISTS initial_state_guard BEFORE INSERT ON submissions
 WHEN NEW.state != 'RECEIVED' BEGIN SELECT RAISE(ABORT, 'must start RECEIVED'); END;
CREATE TRIGGER IF NOT EXISTS transition_guard BEFORE UPDATE OF state ON submissions
 WHEN NEW.state != OLD.state AND NOT EXISTS
 (SELECT 1 FROM allowed_transitions WHERE old=OLD.state AND new=NEW.state)
 BEGIN SELECT RAISE(ABORT, 'illegal state transition'); END;
CREATE TRIGGER IF NOT EXISTS approval_publication_guard BEFORE UPDATE OF state ON submissions
 WHEN NEW.state='PUBLISHED' AND (OLD.state!='APPROVED' OR NOT EXISTS
 (SELECT 1 FROM decisions WHERE submission_id=OLD.id AND target='APPROVED'))
 BEGIN SELECT RAISE(ABORT, 'publication requires an approved decision'); END;
"""

IMAGE_PILOT_SCHEMA = """
CREATE TABLE image_pilot_identity (
 singleton INTEGER PRIMARY KEY CHECK(singleton=1), config_sha256 TEXT NOT NULL
);
CREATE TRIGGER image_pilot_publication_guard BEFORE UPDATE OF state ON submissions
 WHEN NEW.state='PUBLISHED'
 BEGIN SELECT RAISE(ABORT, 'image pilot media stays private'); END;
"""


@dataclass(frozen=True)
class Claim:
    job_id: int
    submission_id: str
    lease_token: str
    scenario: Scenario
    config_sha256: str
    media_sha256: str
    media: bytes = field(repr=False)


def schema_snapshot(connection: sqlite3.Connection) -> tuple[int, bool]:
    # A separate PRAGMA/table query without a read transaction can observe the
    # old version followed by another process's newly committed tables.
    connection.execute("BEGIN")
    try:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        populated = (
            connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchone()
            is not None
        )
        return version, populated
    finally:
        connection.rollback()


class Store:
    def __init__(self, settings: Settings, clock: Callable[[], float] = time.time) -> None:
        self.settings = settings
        self.clock = clock
        self._accepted_images: set[str] = set()
        self._image_lock = threading.RLock()
        validate_data_directory(settings.data_dir)
        existing = settings.data_dir / "airlock.sqlite3"
        if existing.is_file() and existing.stat().st_size:
            with closing(sqlite3.connect(existing.as_uri() + "?mode=ro", uri=True)) as check:
                version, populated = schema_snapshot(check)
                if version == 0 and populated:
                    raise ValueError("Refused populated unversioned database")
                if version not in (0, 1, 2, 3, 4, CURRENT_SCHEMA):
                    raise ValueError("Unsupported database schema")
        if (settings.data_dir / ".airlock-maintenance").exists():
            raise WorkflowError("MAINTENANCE_ACTIVE", 503)
        settings.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = settings.data_dir / "airlock.sqlite3"
        if os.name == "posix":
            # This is a dedicated application directory, never a shared user folder.
            settings.data_dir.chmod(0o700)
            descriptor = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
            try:
                os.fchmod(descriptor, 0o600)
            finally:
                os.close(descriptor)
            for suffix in ("-wal", "-shm", "-journal"):
                journal = self.path.with_name(self.path.name + suffix)
                if journal.exists():
                    journal.chmod(0o600)
        deadline = time.monotonic() + settings.startup_seconds
        while True:
            try:
                self._initialize()
                break
            except sqlite3.OperationalError as error:
                if (
                    error.sqlite_errorcode & 255 not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
                    or time.monotonic() >= deadline
                ):
                    raise
                time.sleep(settings.poll_seconds)

    def _initialize(self) -> None:
        with self.connection() as connection:
            version, populated = schema_snapshot(connection)
            if version in (1, 2, 3, 4):
                raise MigrationRequired(
                    "Schema 1/2/3/4 requires explicit offline migration; run airlock migrate"
                )
            if version not in (0, CURRENT_SCHEMA):
                raise ValueError("Unsupported database schema")
            if version == 0 and populated:
                raise ValueError("Refused populated unversioned database")
            if connection.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
                connection.execute("PRAGMA journal_mode=WAL")
            if version == CURRENT_SCHEMA:
                self._check_image_pilot_identity(connection)
                # Restore idempotent audit guards for previously initialized stores.
                execute_script(
                    connection,
                    SCHEMA[
                        SCHEMA.index(
                            "CREATE TRIGGER IF NOT EXISTS audit_no_replace"
                        ) : SCHEMA.index("CREATE TRIGGER IF NOT EXISTS initial_state_guard")
                    ],
                )
                return
            if version != 0:
                raise ValueError("Unsupported database schema")
            connection.execute("BEGIN IMMEDIATE")
            try:
                # Recheck after obtaining the writer lock during simultaneous startup.
                if connection.execute("PRAGMA user_version").fetchone()[0] == 0:
                    if connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                    ).fetchall():
                        raise ValueError("Refused populated unversioned database")
                    execute_script(connection, SCHEMA)
                    history_schema = HISTORY_SCHEMA
                    if self.settings.image_pilot and self.settings.image_pilot_auto:
                        history_schema = image_pilot_history_schema()
                    elif self.settings.exposure and not self.settings.image_pilot:
                        # The temporary exposure workflow records a decision with
                        # validated detector evidence and no simulated score.
                        history_schema = history_schema.replace(
                            "OR (simulated_score IS NOT NULL AND simulated_score BETWEEN 0 AND 1)),",
                            "OR (simulated_score IS NOT NULL AND simulated_score BETWEEN 0 AND 1)"
                            f" OR (simulated_score IS NULL AND policy_version='{EXPOSURE_POLICY_VERSION}'"
                            " AND ((target='APPROVED' AND reason='EXPOSURE_NOT_DETECTED')"
                            " OR (target='REJECTED' AND reason='EXPOSURE_DETECTED')))),",
                        )
                    execute_script(connection, history_schema)
                    connection.execute("DROP TABLE decisions")
                    # Only a newly created, opt-in temporary local store uses this
                    # eligibility guard. Persistent mock schema/migrations stay unchanged.
                    guards = GUARDS
                    if self.settings.detector.enabled:
                        guards = guards.replace(
                            "p.reason='MOCK_UNCERTAIN'",
                            "p.reason='LOCAL_SCORES_UNVALIDATED' AND EXISTS(SELECT 1 FROM scan_evidence e WHERE e.decision_id=p.id)",
                        )
                    execute_script(connection, guards)
                    execute_script(connection, EVIDENCE_SCHEMA)
                    upgrade_appeals(connection, local=self.settings.detector.enabled)
                    execute_script(connection, LAYER2_SCHEMA)
                    if self.settings.image_pilot:
                        review_hash = self.settings.image_pilot_review_sha256
                        if review_hash is None:
                            raise ValueError("Image pilot storage profile or configuration differs")
                        execute_script(connection, IMAGE_PILOT_SCHEMA)
                        connection.execute(
                            "INSERT INTO image_pilot_identity VALUES (1,?)",
                            (review_hash,),
                        )
                    connection.executemany(
                        "INSERT OR IGNORE INTO allowed_transitions(old,new) VALUES (?,?)",
                        [
                            (old.value, new.value)
                            for old, targets in TRANSITIONS.items()
                            for new in targets
                        ],
                    )
                    connection.execute(f"PRAGMA user_version={CURRENT_SCHEMA}")
                self._check_image_pilot_identity(connection)
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def _check_image_pilot_identity(self, connection: sqlite3.Connection) -> None:
        table = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='image_pilot_identity'"
        ).fetchone()
        if table is None and not self.settings.image_pilot:
            return
        if table is not None and self.settings.image_pilot:
            identity = connection.execute(
                "SELECT config_sha256 FROM image_pilot_identity WHERE singleton=1"
            ).fetchone()
            try:
                profile = self.settings.image_pilot_profile(self.settings.config_sha256)
            except ValueError:
                raise ValueError("Image pilot storage profile or configuration differs") from None
            if (
                identity
                and identity[0] == self.settings.image_pilot_review_sha256
                and profile.image_pilot_auto == self.settings.image_pilot_auto
                and profile.policy_version == self.settings.policy_version
            ):
                if profile.image_pilot_auto and not image_pilot_routing_schema_ready(connection):
                    raise MigrationRequired(
                        "Image pilot automatic routing requires an explicit offline migration"
                    )
                return
        raise ValueError("Image pilot storage profile or configuration differs")

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        if (self.settings.data_dir / ".airlock-maintenance").exists():
            raise WorkflowError("MAINTENANCE_ACTIVE", 503)
        connection = sqlite3.connect(
            self.path, timeout=self.settings.sqlite_seconds, isolation_level=None
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def _row(self, connection: sqlite3.Connection, submission_id: str) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM submissions WHERE id=?", (submission_id,)
        ).fetchone()
        if row is None:
            raise WorkflowError("NOT_FOUND", 404)
        return row

    def _audit(
        self,
        connection: sqlite3.Connection,
        row: sqlite3.Row,
        old: State | None,
        new: State,
        reason: str,
        actor: str,
        layer2_decision_id: str | None = None,
        *,
        event: str = "STATE_CHANGE",
    ) -> None:
        decision = connection.execute(
            "SELECT * FROM decision_history WHERE id=?", (row["effective_decision_id"],)
        ).fetchone()
        layer2 = None
        if layer2_decision_id is not None:
            layer2 = connection.execute(
                "SELECT * FROM layer2_decisions WHERE id=? AND submission_id=?",
                (layer2_decision_id, row["id"]),
            ).fetchone()
            if layer2 is None:
                raise WorkflowError("LAYER2_AUDIT_BINDING_REQUIRED")
        provenance = layer2 if layer2 is not None else row
        connection.execute(
            """INSERT INTO audit_log(submission_id,event,from_state,to_state,reason_codes,
            actor,policy_version,model_version,config_sha256,created_at,decision_id,task_id,review_policy_version,review_policy_sha256,layer2_decision_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                row["id"],
                event,
                old.value if old else None,
                new.value,
                json.dumps([reason]),
                actor,
                provenance["policy_version"],
                provenance["model_version"],
                provenance["config_sha256"],
                self.clock(),
                decision["id"] if decision else None,
                decision["task_id"] if decision else None,
                decision["review_policy_version"] if decision else None,
                decision["review_policy_sha256"] if decision else None,
                layer2_decision_id,
            ),
        )

    def _transition(
        self,
        connection: sqlite3.Connection,
        submission_id: str,
        target: State,
        reason: str,
        actor: str = "worker",
        *,
        layer2_decision_id: str | None = None,
    ) -> None:
        row = self._row(connection, submission_id)
        old = State(row["state"])
        if target not in TRANSITIONS[old]:
            raise WorkflowError("ILLEGAL_STATE_TRANSITION")
        connection.execute(
            "UPDATE submissions SET state=? WHERE id=?", (target.value, submission_id)
        )
        self._audit(connection, row, old, target, reason, actor, layer2_decision_id)

    def personal_image(self, media: bytes) -> bool:
        if self.settings.image_pilot:
            from airlock.image_decode import canonical_shape

            try:
                canonical_shape(media, self.settings.images.limits)
            except ValueError:
                return False
            return True
        return self.settings.images.enabled and hashlib.sha256(media).hexdigest() in getattr(
            self, "_accepted_images", ()
        )

    def admitted(self, media: bytes, digest: str | None = None) -> bool:
        actual = hashlib.sha256(media).hexdigest()
        if self.settings.image_pilot:
            return (digest is None or actual == digest) and self.personal_image(media)
        return (digest is None or actual == digest) and (
            self.settings.approved_fixtures.get(actual) == media or self.personal_image(media)
        )

    def submit_image(self, owner, media, scenario, key):
        from airlock.image_decode import canonical_shape

        if not self.settings.images.enabled:
            raise WorkflowError("NOT_FOUND", 404)
        if self.settings.image_pilot:
            return self.submit(owner, media, scenario, key)
        canonical_shape(media, self.settings.images.limits)
        digest = hashlib.sha256(media).hexdigest()
        with self._image_lock:
            known = digest in getattr(self, "_accepted_images", ())
            if (
                not known
                and len(self._accepted_images) >= self.settings.images.limits["max_session_images"]
            ):
                raise WorkflowError("DEMO_IMAGE_QUOTA_EXCEEDED", 413)
            self._accepted_images.add(digest)
            try:
                return self.submit(owner, media, scenario, key)
            except BaseException:
                if not known:
                    self._accepted_images.discard(digest)
                raise

    def submit(self, owner: str, media: bytes, scenario: Scenario, key: str) -> str:
        if not key.isascii() or not 1 <= len(key) <= 128:
            raise WorkflowError("INVALID_IDEMPOTENCY_KEY", 400)
        if not media:
            raise WorkflowError("MEDIA_UNREADABLE", 422)
        video_digest = hashlib.sha256(media).hexdigest()
        file_limit = (
            self.settings.video.limits["max_file_bytes"]
            if video_digest in self.settings.video.fixtures
            else (
                self.settings.images.limits["max_normalized_bytes"]
                if self.personal_image(media)
                else self.settings.max_file_bytes
            )
        )
        if len(media) > file_limit:
            raise WorkflowError("FILE_SIZE_EXCEEDED", 413)
        digest = hashlib.sha256(media).hexdigest()
        if not self.admitted(media, digest):
            raise WorkflowError("FIXTURE_NOT_APPROVED", 422)
        if not isinstance(scenario, Scenario):
            raise WorkflowError("INVALID_MOCK_SCENARIO", 422)
        if self.settings.image_pilot and scenario != Scenario.HOLD:
            raise WorkflowError("MOCK_SCENARIO_DISABLED", 422)
        upload_key = hashlib.sha256(key.encode("ascii")).hexdigest()
        with self.transaction() as connection:
            existing = connection.execute(
                "SELECT id,fingerprint,config_sha256 FROM submissions WHERE owner=? AND upload_key=?",
                (owner, upload_key),
            ).fetchone()
            fingerprint_config = self.settings.config_sha256
            if existing and self.settings.image_pilot:
                try:
                    fingerprint_config = self.settings.image_pilot_profile(
                        existing["config_sha256"]
                    ).config_sha256
                except ValueError:
                    raise WorkflowError("IDEMPOTENCY_CONFLICT") from None
            fingerprint = hashlib.sha256(
                f"{digest}:{scenario.value}:{fingerprint_config}".encode()
            ).hexdigest()
            if existing:
                if existing["fingerprint"] != fingerprint:
                    raise WorkflowError("IDEMPOTENCY_CONFLICT")
                return str(existing["id"])
            if self.personal_image(media):
                placeholders = ",".join("?" for _ in self.settings.approved_fixtures)
                count, total = connection.execute(
                    f"SELECT COUNT(*),COALESCE(SUM(length(media)),0) FROM submissions WHERE media_sha256 NOT IN ({placeholders})",
                    tuple(self.settings.approved_fixtures),
                ).fetchone()
                limits = self.settings.images.limits
                if (
                    count >= limits["max_session_images"]
                    or total + len(media) > limits["max_session_bytes"]
                ):
                    raise WorkflowError(
                        "IMAGE_PILOT_STORAGE_FULL"
                        if self.settings.image_pilot
                        else "DEMO_IMAGE_QUOTA_EXCEEDED",
                        413,
                    )
            submission_id = uuid.uuid4().hex
            connection.execute(
                """INSERT INTO submissions(id,owner,state,media,media_sha256,scenario,upload_key,
                fingerprint,policy_version,model_version,config_sha256,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    submission_id,
                    owner,
                    State.RECEIVED.value,
                    media,
                    digest,
                    scenario.value,
                    upload_key,
                    fingerprint,
                    self.settings.policy_version,
                    self.settings.model_version,
                    self.settings.config_sha256,
                    self.clock(),
                ),
            )
            self._audit(
                connection,
                self._row(connection, submission_id),
                None,
                State.RECEIVED,
                "UPLOAD_ACCEPTED",
                owner,
            )
            self._transition(connection, submission_id, State.QUARANTINED, "PRIVATE_STORAGE", owner)
            connection.execute(
                "INSERT INTO jobs(submission_id,job_key,status) VALUES (?,?,'pending')",
                (submission_id, f"{submission_id}:1:{self.settings.config_sha256}"),
            )
            return submission_id

    def get(self, submission_id: str, owner: str | None = None) -> dict:
        with self.connection() as connection:
            # Read state, decision, and scanner evidence from the same snapshot.
            connection.execute("BEGIN")
            row = connection.execute(
                """SELECT s.id,s.owner,s.state,s.media_sha256,s.revision,s.effective_decision_id,s.config_sha256,
                EXISTS(SELECT 1 FROM appeals a WHERE a.submission_id=s.id) AS has_appeal,
                d.reason AS decision_reason
                FROM submissions s LEFT JOIN decision_history d ON d.id=s.effective_decision_id WHERE s.id=?""",
                (submission_id,),
            ).fetchone()
            if row is None:
                raise WorkflowError("NOT_FOUND", 404)
            if owner is not None and row["owner"] != owner:
                raise WorkflowError("NOT_FOUND", 404)
            state = State(row["state"])
            decision_reason = row["decision_reason"]
            profile = (
                self.settings.image_pilot_profile(row["config_sha256"])
                if self.settings.image_pilot
                else self.settings
            )
            hidden_escalation = owner is not None and state == State.ESCALATED
            verdict = {
                State.APPROVED: "APPROVE",
                State.PUBLISHED: "APPROVE",
                State.REJECTED: "REJECT",
                State.HELD: "HOLD",
                State.APPEALED: "HOLD",
                State.ESCALATED: "HOLD",
                State.REMOVED: "HOLD",
            }.get(state)
            score_summary = {}
            if self.settings.detector.enabled:
                evidence_row = connection.execute(
                    "SELECT e.payload FROM scan_evidence e JOIN decision_history d ON d.id=e.decision_id WHERE d.submission_id=? AND d.source='automatic' ORDER BY d.sequence LIMIT 1",
                    (submission_id,),
                ).fetchone()
                if evidence_row:
                    from airlock.local_detector import pilot_exposure_decision, validated_evidence

                    evidence = validated_evidence(
                        json.loads(evidence_row["payload"]), profile, row["media_sha256"]
                    )
                    score_summary = {
                        "calibrated": False,
                        "automatic_routing": evidence["routing"],
                        "model_version": profile.model_version,
                    }
                    if profile.exposure:
                        score_summary["detector_prediction"] = evidence["prediction"]
                        if (
                            profile.image_pilot_auto
                            and state == State.HELD
                            and decision_reason == "LOCAL_SCORES_UNVALIDATED"
                        ):
                            routed_state, routed_reason = pilot_exposure_decision(evidence, profile)
                            if routed_state == State.HELD:
                                decision_reason = routed_reason
                        if (
                            state == State.APPROVED
                            and decision_reason == "EXPOSURE_NOT_DETECTED"
                            and evidence["prediction"]["label"] == "no_exposure_detected"
                            and row["media_sha256"] == profile.breastfeeding_reference_sha256
                        ):
                            score_summary["approval_context"] = "breastfeeding_reference"
                    else:
                        scores = evidence["scores"]
                        label = max(scores, key=scores.__getitem__)
                        prediction = (
                            {"label": "uncertain", "score": None}
                            if scores["normal"] == scores["nsfw"]
                            else {"label": label, "score": scores[label]}
                        )
                        score_summary.update(detector_scores=scores, detector_prediction=prediction)
            return {
                **score_summary,
                "id": submission_id,
                "state": State.HELD.value if hidden_escalation else state.value,
                "verdict": verdict,
                "reason_codes": ["UNDER_REVIEW"]
                if hidden_escalation
                else ["POST_PUBLICATION_REMOVAL"]
                if state == State.REMOVED
                else ["APPEAL_PENDING"]
                if state == State.APPEALED
                else ([decision_reason] if decision_reason else ["SCAN_PENDING"]),
                "appeal": {
                    "available": self.settings.review.enabled
                    and state == State.REJECTED
                    and not row["has_appeal"],
                    "requested": bool(row["has_appeal"]),
                    "base_decision_id": row["effective_decision_id"]
                    if state == State.REJECTED
                    else None,
                    "revision": row["revision"] if not hidden_escalation else None,
                },
                "simulation": not self.settings.detector.enabled,
                "message": "Private image pilot. Eligible holds can be reviewed."
                if profile.image_pilot_auto
                else "Private image pilot. A reviewer decides after a successful scan."
                if profile.image_pilot
                else "Private demo decision based on the exposure check or human review."
                if self.settings.exposure
                else "Experimental local scores; automatic HOLD until validation."
                if self.settings.detector.enabled
                else (
                    "Personal image workflow with simulated decisions; not a content assessment."
                    if row["media_sha256"] in self._accepted_images
                    else "Safe fixture workflow with simulated decisions."
                ),
            }

    def media(self, submission_id: str, *, owner: str | None = None, public: bool = False) -> bytes:
        with self.connection() as connection:
            row = self._row(connection, submission_id)
            if public:
                if row["state"] != State.PUBLISHED.value:
                    raise WorkflowError("NOT_FOUND", 404)
            elif owner is None or row["owner"] != owner:
                raise WorkflowError("NOT_FOUND", 404)
            if not public and row["state"] == State.ESCALATED.value:
                raise WorkflowError("NOT_FOUND", 404)
            if public:
                self._approved(connection, row, published=True)
            content = bytes(row["media"])
            if not self.admitted(content, row["media_sha256"]):
                raise WorkflowError("STORAGE_INTEGRITY_ERROR", 503)
            return content

    def audit(self, submission_id: str) -> list[dict]:
        with self.connection() as connection:
            self._row(connection, submission_id)
            rows = connection.execute(
                "SELECT * FROM audit_log WHERE submission_id=? ORDER BY id", (submission_id,)
            ).fetchall()
            return [{**dict(row), "reason_codes": json.loads(row["reason_codes"])} for row in rows]

    def claim(self) -> Claim | None:
        with self.transaction() as connection:
            row = connection.execute(
                """SELECT j.id job_id,s.* FROM jobs j JOIN submissions s ON s.id=j.submission_id
                WHERE j.status='pending' AND s.state='QUARANTINED' ORDER BY j.id LIMIT 1"""
            ).fetchone()
            if row is None:
                return None
            token = uuid.uuid4().hex
            self._transition(connection, row["id"], State.SCANNING, "MOCK_SCAN_STARTED")
            connection.execute(
                "UPDATE jobs SET status='running',lease_token=?,lease_until=? WHERE id=?",
                (
                    token,
                    self.clock()
                    + (
                        self.settings.video.limits["lease_seconds"]
                        if row["media_sha256"] in self.settings.video.fixtures
                        else (
                            self.settings.detector.limits["lease_seconds"]
                            if self.settings.detector.enabled
                            else self.settings.lease_seconds
                        )
                    ),
                    row["job_id"],
                ),
            )
            return Claim(
                row["job_id"],
                row["id"],
                token,
                Scenario(row["scenario"]),
                row["config_sha256"],
                row["media_sha256"],
                bytes(row["media"]),
            )

    def _decision(
        self, connection: sqlite3.Connection, submission_id: str, outcome: Outcome
    ) -> None:
        if not isinstance(outcome.state, State) or outcome.state not in TRANSITIONS[State.SCANNING]:
            raise WorkflowError("INVALID_SCAN_OUTCOME")
        if (
            self.settings.image_pilot
            and outcome.state != State.HELD
            and (
                not self.settings.image_pilot_auto
                or self.settings.exposure is None
                or outcome.state not in (State.APPROVED, State.REJECTED)
            )
        ):
            raise WorkflowError("AUTOMATIC_DETECTOR_VERDICTS_DISABLED")
        exposure_decisive = self.settings.exposure and outcome.state in (
            State.APPROVED,
            State.REJECTED,
        )
        if self.settings.exposure and (outcome.evidence is not None or exposure_decisive):
            from airlock.local_detector import (
                exposure_workflow_decision,
                validated_exposure_evidence,
            )

            row = self._row(connection, submission_id)
            try:
                evidence = validated_exposure_evidence(
                    outcome.evidence, self.settings, row["media_sha256"]
                )
                if (
                    exposure_workflow_decision(evidence, self.settings)
                    != (outcome.state, outcome.reason)
                    or outcome.simulated_score is not None
                    or row["config_sha256"] != self.settings.config_sha256
                ):
                    raise ValueError("Exposure decision does not match evidence")
            except (ValueError, KeyError, TypeError):
                raise WorkflowError("INVALID_LOCAL_DETECTOR_EVIDENCE") from None
        elif self.settings.detector.enabled:
            if outcome.state != State.HELD or outcome.simulated_score is not None:
                raise WorkflowError("AUTOMATIC_DETECTOR_VERDICTS_DISABLED")
            if outcome.evidence is not None and outcome.reason != "LOCAL_SCORES_UNVALIDATED":
                raise WorkflowError("INVALID_LOCAL_DETECTOR_EVIDENCE")
            if outcome.reason == "LOCAL_SCORES_UNVALIDATED":
                from airlock.local_detector import validated_evidence

                row = self._row(connection, submission_id)
                try:
                    validated_evidence(outcome.evidence, self.settings, row["media_sha256"])
                except (ValueError, KeyError, TypeError):
                    raise WorkflowError("INVALID_LOCAL_DETECTOR_EVIDENCE") from None
        score = outcome.simulated_score
        if score is not None and (
            isinstance(score, bool)
            or not isinstance(score, (int, float))
            or not math.isfinite(score)
            or not 0 <= score <= 1
        ):
            raise WorkflowError("INVALID_SCAN_SCORE")
        if (
            outcome.state in (State.APPROVED, State.REJECTED)
            and score is None
            and not exposure_decisive
        ):
            raise WorkflowError("DECISIVE_MOCK_OUTCOME_REQUIRES_SCORE")
        identifier = self.append_decision(connection, submission_id, outcome, "automatic", "worker")
        if outcome.evidence is not None:
            connection.execute(
                "INSERT INTO scan_evidence VALUES(?,?)",
                (identifier, json.dumps(outcome.evidence, sort_keys=True)),
            )
        self._transition(connection, submission_id, outcome.state, outcome.reason)
        if self.settings.review.enabled:
            from airlock.reviews import Reviews

            Reviews(self).ensure_tasks(connection, optional=True)

    def append_decision(
        self,
        connection: sqlite3.Connection,
        submission_id: str,
        outcome: Outcome,
        source: str,
        actor: str,
        *,
        task_id: str | None = None,
        review_version: str | None = None,
        review_hash: str | None = None,
        note: str | None = None,
    ) -> str:
        row = self._row(connection, submission_id)
        identifier = uuid.uuid4().hex
        sequence = connection.execute(
            "SELECT COALESCE(MAX(sequence),0)+1 FROM decision_history WHERE submission_id=?",
            (submission_id,),
        ).fetchone()[0]
        connection.execute(
            """INSERT INTO decision_history
          (id,submission_id,sequence,parent_id,source,target,reason,simulated_score,actor,created_at,
           media_sha256,policy_version,model_version,config_sha256,task_id,review_policy_version,review_policy_sha256,note)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                identifier,
                submission_id,
                sequence,
                row["effective_decision_id"],
                source,
                outcome.state.value,
                outcome.reason,
                outcome.simulated_score,
                actor,
                self.clock(),
                row["media_sha256"],
                row["policy_version"],
                row["model_version"],
                row["config_sha256"],
                task_id,
                review_version,
                review_hash,
                note,
            ),
        )
        connection.execute(
            "UPDATE submissions SET effective_decision_id=?,revision=revision+1 WHERE id=?",
            (identifier, submission_id),
        )
        return identifier

    def _approved(
        self, connection: sqlite3.Connection, row: sqlite3.Row, *, published: bool = False
    ) -> None:
        if self.settings.exposure:
            raise WorkflowError("EXPOSURE_DEMO_PRIVATE")
        history = connection.execute(
            "SELECT * FROM decision_history WHERE submission_id=? ORDER BY sequence", (row["id"],)
        ).fetchall()
        parent = None
        for sequence, decision in enumerate(history, 1):
            if (
                decision["sequence"] != sequence
                or decision["parent_id"] != parent
                or decision["media_sha256"] != row["media_sha256"]
                or any(
                    decision[key] != row[key]
                    for key in ("policy_version", "model_version", "config_sha256")
                )
            ):
                raise WorkflowError("PUBLICATION_REQUIRES_APPROVED_DECISION")
            parent = decision["id"]
        if (
            not history
            or parent != row["effective_decision_id"]
            or history[-1]["target"] != "APPROVED"
            or (published and row["published_decision_id"] != parent)
        ):
            raise WorkflowError("PUBLICATION_REQUIRES_APPROVED_DECISION")
        if row["media_sha256"] in self.settings.video.fixtures:
            evidence = connection.execute(
                "SELECT payload FROM scan_evidence WHERE decision_id=?", (history[0]["id"],)
            ).fetchone()
            try:
                value = json.loads(evidence["payload"]) if evidence else None
                valid = (
                    isinstance(value, dict)
                    and value["media_sha256"] == row["media_sha256"]
                    and value["simulation"] is True
                    and len(value["frames"]) == len(value["sample_indices"])
                    and all(frame["processed"] is True for frame in value["frames"])
                    and value["features"]["maximum"] == history[0]["simulated_score"]
                )
            except (KeyError, TypeError, ValueError):
                valid = False
            if not valid:
                raise WorkflowError("PUBLICATION_REQUIRES_VIDEO_EVIDENCE")
        if row["model_version"].startswith("local-"):
            if (
                history[-1]["source"] != "human"
                or history[0]["reason"] != "LOCAL_SCORES_UNVALIDATED"
            ):
                raise WorkflowError("LOCAL_DETECTOR_REQUIRES_HUMAN_APPROVAL")
            evidence = connection.execute(
                "SELECT payload FROM scan_evidence WHERE decision_id=?", (history[0]["id"],)
            ).fetchone()
            if not evidence:
                raise WorkflowError("LOCAL_DETECTOR_REQUIRES_EVIDENCE")
            from airlock.local_detector import validated_evidence

            try:
                validated_evidence(
                    json.loads(evidence["payload"]), self.settings, row["media_sha256"]
                )
            except (ValueError, KeyError, TypeError):
                raise WorkflowError("INVALID_LOCAL_DETECTOR_EVIDENCE") from None
        content = bytes(row["media"])
        if not self.admitted(content, row["media_sha256"]):
            raise WorkflowError("STORAGE_INTEGRITY_ERROR", 503)

    def complete(self, claim: Claim, outcome: Outcome) -> bool:
        with self.transaction() as connection:
            job = connection.execute("SELECT * FROM jobs WHERE id=?", (claim.job_id,)).fetchone()
            if (
                job is None
                or job["status"] != "running"
                or job["lease_token"] != claim.lease_token
                or job["lease_until"] <= self.clock()
                or job["submission_id"] != claim.submission_id
            ):
                return False
            if self._row(connection, claim.submission_id)["state"] != State.SCANNING.value:
                return False
            self._decision(connection, claim.submission_id, outcome)
            connection.execute(
                "UPDATE jobs SET status='done',lease_token=NULL,lease_until=NULL WHERE id=?",
                (claim.job_id,),
            )
            return True

    def recover_expired(self) -> int:
        with self.transaction() as connection:
            rows = connection.execute(
                "SELECT * FROM jobs WHERE status='running' AND lease_until<=?", (self.clock(),)
            ).fetchall()
            for job in rows:
                self._decision(
                    connection, job["submission_id"], Outcome(State.HELD, "WORKER_INTERRUPTED")
                )
                connection.execute(
                    "UPDATE jobs SET status='done',lease_token=NULL,lease_until=NULL WHERE id=?",
                    (job["id"],),
                )
            return len(rows)

    def publish(self, submission_id: str, actor: str = "worker", owner: str | None = None) -> bool:
        with self.transaction() as connection:
            row = self._row(connection, submission_id)
            if owner is not None and row["owner"] != owner:
                raise WorkflowError("NOT_FOUND", 404)
            if row["state"] == State.PUBLISHED.value:
                return False
            if row["state"] != State.APPROVED.value:
                raise WorkflowError("PUBLICATION_REQUIRES_APPROVAL")
            self._approved(connection, row)
            self._transition(
                connection, submission_id, State.PUBLISHED, "APPROVED_PUBLICATION", actor
            )
            connection.execute(
                "UPDATE submissions SET published_at=?,published_decision_id=effective_decision_id WHERE id=?",
                (self.clock(), submission_id),
            )
            return True

    def publish_ready(self) -> int:
        with self.connection() as connection:
            ids = [
                row[0]
                for row in connection.execute(
                    "SELECT id FROM submissions WHERE state='APPROVED' ORDER BY created_at"
                ).fetchall()
            ]
        published = 0
        for submission_id in ids:
            try:
                published += self.publish(submission_id)
            except WorkflowError:
                # One inconsistent approval must not starve unrelated pending jobs.
                continue
        return published
