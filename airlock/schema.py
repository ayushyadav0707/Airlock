"""SQLite schema evolution. Older stores require explicit offline migration."""

import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

from airlock.config import IMAGE_PILOT_AUTO_POLICY_VERSION, Settings
from airlock.storage_paths import validate_data_directory

CURRENT_SCHEMA = 5


class MigrationRequired(ValueError):
    """A legacy database must be upgraded explicitly with writers stopped."""


HISTORY_SCHEMA = """
CREATE TABLE decision_history (
 id TEXT PRIMARY KEY, submission_id TEXT NOT NULL REFERENCES submissions(id),
 sequence INTEGER NOT NULL, parent_id TEXT REFERENCES decision_history(id),
 source TEXT NOT NULL CHECK(source IN ('automatic','human')), target TEXT NOT NULL,
 reason TEXT NOT NULL, simulated_score REAL, actor TEXT NOT NULL, created_at REAL NOT NULL,
 media_sha256 TEXT NOT NULL, policy_version TEXT NOT NULL, model_version TEXT NOT NULL,
 config_sha256 TEXT NOT NULL, review_policy_version TEXT, review_policy_sha256 TEXT,
 task_id TEXT, note TEXT, migrated INTEGER NOT NULL DEFAULT 0,
 CHECK(source!='human' OR (simulated_score IS NULL AND task_id IS NOT NULL AND review_policy_version IS NOT NULL AND review_policy_sha256 IS NOT NULL)),
 CHECK(source!='automatic' OR target NOT IN ('APPROVED','REJECTED') OR (simulated_score IS NOT NULL AND simulated_score BETWEEN 0 AND 1)),
 UNIQUE(submission_id,sequence)
);
ALTER TABLE audit_log ADD COLUMN decision_id TEXT REFERENCES decision_history(id);
ALTER TABLE audit_log ADD COLUMN task_id TEXT;
ALTER TABLE audit_log ADD COLUMN review_policy_version TEXT;
ALTER TABLE audit_log ADD COLUMN review_policy_sha256 TEXT;
ALTER TABLE submissions ADD COLUMN effective_decision_id TEXT REFERENCES decision_history(id);
ALTER TABLE submissions ADD COLUMN published_decision_id TEXT REFERENCES decision_history(id);
ALTER TABLE submissions ADD COLUMN revision INTEGER NOT NULL DEFAULT 0;
CREATE TABLE review_tasks (
 id TEXT PRIMARY KEY, submission_id TEXT NOT NULL REFERENCES submissions(id),
 kind TEXT NOT NULL DEFAULT 'hold' CHECK(kind='hold'), base_revision INTEGER NOT NULL,
 base_decision_id TEXT NOT NULL REFERENCES decision_history(id),
 policy_version TEXT NOT NULL, policy_sha256 TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('OPEN','CLAIMED','COMPLETED','CANCELLED')),
 generation INTEGER NOT NULL DEFAULT 0, assignee TEXT, capability_hash TEXT,
 expires_at REAL, created_at REAL NOT NULL, completed_at REAL
);
CREATE UNIQUE INDEX active_review ON review_tasks(submission_id,base_decision_id)
 WHERE status IN ('OPEN','CLAIMED');
CREATE TABLE review_commands (
 actor TEXT NOT NULL, task_id TEXT NOT NULL REFERENCES review_tasks(id), key_hash TEXT NOT NULL,
 kind TEXT NOT NULL, fingerprint TEXT NOT NULL, result TEXT NOT NULL,
 PRIMARY KEY(actor,task_id,key_hash)
);
CREATE TABLE maintenance_commands (id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, result TEXT NOT NULL);
"""

_SIMULATED_DECISIVE_SCORE = "(simulated_score IS NOT NULL AND simulated_score BETWEEN 0 AND 1)"
_LEGACY_IMAGE_PILOT_EXPOSURE_REASONS = (
    ("APPROVED", "EXPOSURE_NOT_DETECTED"),
    ("REJECTED", "EXPOSURE_DETECTED"),
)
_IMAGE_PILOT_EXPOSURE_REASONS = (
    *_LEGACY_IMAGE_PILOT_EXPOSURE_REASONS,
    ("APPROVED", "EXPOSURE_BELOW_REVIEW_THRESHOLD"),
)
_DECISION_HISTORY_TRIGGERS = (
    "approval_publication_guard",
    "decision_history_no_delete",
    "decision_history_no_update",
    "effective_guard",
    "history_chain",
    "history_no_replace",
    "layer2_publication_guard",
    "view_event_publication_guard",
)


def image_pilot_history_schema() -> str:
    """Allow the automatic pilot policy to record evidence-based decisions without scores."""
    return _image_pilot_history_schema(_IMAGE_PILOT_EXPOSURE_REASONS)


def _image_pilot_history_schema(reasons: tuple[tuple[str, str], ...]) -> str:
    matching_reason = " OR ".join(
        f"(target='{target}' AND reason='{reason}')" for target, reason in reasons
    )
    return HISTORY_SCHEMA.replace(
        _SIMULATED_DECISIVE_SCORE,
        f"((policy_version!='{IMAGE_PILOT_AUTO_POLICY_VERSION}' AND {_SIMULATED_DECISIVE_SCORE})"
        f" OR (policy_version='{IMAGE_PILOT_AUTO_POLICY_VERSION}' AND simulated_score IS NULL"
        f" AND ({matching_reason})))",
        1,
    )


def _decision_history_definition(schema: str) -> str:
    return schema.split(";", 1)[0].strip()


def _decision_history_table(connection: sqlite3.Connection) -> str | None:
    row = connection.execute(
        "SELECT sql FROM sqlite_schema WHERE type='table' AND name='decision_history'"
    ).fetchone()
    if row is None:
        return None
    # SQLite adds quotes to the table name when the rebuilt table is renamed.
    return row[0].replace('CREATE TABLE "decision_history"', "CREATE TABLE decision_history", 1)


def image_pilot_routing_schema_ready(connection: sqlite3.Connection) -> bool:
    return _decision_history_table(connection) == _decision_history_definition(
        image_pilot_history_schema()
    )


def upgrade_image_pilot_routing(connection: sqlite3.Connection) -> None:
    """Rebuild only the pilot decision table after writers stop and a backup is verified."""
    if connection.in_transaction:
        raise ValueError("Pilot routing upgrade requires a connection outside a transaction")
    foreign_keys = connection.execute("PRAGMA foreign_keys").fetchone()[0]
    connection.execute("PRAGMA foreign_keys=OFF")
    try:
        connection.execute("BEGIN IMMEDIATE")
        pilot_objects = connection.execute(
            """SELECT count(*) FROM sqlite_schema
            WHERE (type='table' AND name='image_pilot_identity')
               OR (type='trigger' AND name='image_pilot_publication_guard')"""
        ).fetchone()[0]
        if (
            pilot_objects != 2
            or connection.execute("PRAGMA user_version").fetchone()[0] != CURRENT_SCHEMA
        ):
            raise ValueError("Pilot routing upgrade requires an existing private image pilot")
        if image_pilot_routing_schema_ready(connection):
            connection.commit()
            return
        prior_schema = _image_pilot_history_schema(_LEGACY_IMAGE_PILOT_EXPOSURE_REASONS)
        if _decision_history_table(connection) not in (
            _decision_history_definition(HISTORY_SCHEMA),
            _decision_history_definition(prior_schema),
        ):
            raise ValueError("Unrecognized image pilot decision schema")
        if connection.execute(
            "SELECT 1 FROM jobs WHERE status IN ('pending','running')"
        ).fetchone():
            raise ValueError("Drain pending and running scans before the pilot routing upgrade")

        placeholders = ",".join("?" for _ in _DECISION_HISTORY_TRIGGERS)
        triggers = dict(
            connection.execute(
                f"SELECT name,sql FROM sqlite_schema WHERE type='trigger' AND name IN ({placeholders})",
                _DECISION_HISTORY_TRIGGERS,
            )
        )
        if triggers.keys() != set(_DECISION_HISTORY_TRIGGERS):
            raise ValueError("Pilot decision history is missing a required trigger")
        for name in _DECISION_HISTORY_TRIGGERS:
            connection.execute(f"DROP TRIGGER {name}")
        new_definition = _decision_history_definition(image_pilot_history_schema()).replace(
            "CREATE TABLE decision_history", "CREATE TABLE new_decision_history", 1
        )
        connection.execute(new_definition)
        connection.execute("INSERT INTO new_decision_history SELECT * FROM decision_history")
        connection.execute("DROP TABLE decision_history")
        connection.execute("ALTER TABLE new_decision_history RENAME TO decision_history")
        for sql in triggers.values():
            connection.execute(sql)
        if (
            not image_pilot_routing_schema_ready(connection)
            or connection.execute("PRAGMA foreign_key_check").fetchone()
            or connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
        ):
            raise ValueError("Pilot routing upgrade failed database validation")
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        if foreign_keys:
            connection.execute("PRAGMA foreign_keys=ON")


GUARDS = """
DROP TRIGGER IF EXISTS approval_publication_guard;
CREATE TRIGGER approval_publication_guard BEFORE UPDATE OF state ON submissions
 WHEN NEW.state='PUBLISHED' AND (OLD.state!='APPROVED' OR NOT EXISTS
 (SELECT 1 FROM decision_history d WHERE d.id=OLD.effective_decision_id
 AND d.submission_id=OLD.id AND d.target='APPROVED' AND d.media_sha256=OLD.media_sha256))
 BEGIN SELECT RAISE(ABORT,'publication requires an effective approved decision'); END;
CREATE TRIGGER history_chain BEFORE INSERT ON decision_history
 WHEN NEW.sequence != COALESCE((SELECT MAX(sequence)+1 FROM decision_history WHERE submission_id=NEW.submission_id),1)
 OR NEW.parent_id IS NOT (SELECT effective_decision_id FROM submissions WHERE id=NEW.submission_id)
 OR (NEW.sequence=1 AND NEW.parent_id IS NOT NULL)
 OR (NEW.sequence>1 AND NOT EXISTS(SELECT 1 FROM decision_history p WHERE p.id=NEW.parent_id AND p.submission_id=NEW.submission_id AND p.sequence=NEW.sequence-1))
 OR (NEW.source='human' AND NOT EXISTS(SELECT 1 FROM decision_history p WHERE p.id=NEW.parent_id AND p.target='HELD' AND p.reason='MOCK_UNCERTAIN'))
 OR NOT EXISTS (SELECT 1 FROM submissions WHERE id=NEW.submission_id AND state IN ('SCANNING','HELD','APPEALED') AND media_sha256=NEW.media_sha256)
 BEGIN SELECT RAISE(ABORT,'invalid decision chain'); END;
CREATE TRIGGER effective_guard BEFORE UPDATE OF effective_decision_id ON submissions
 WHEN NEW.effective_decision_id IS NOT OLD.effective_decision_id AND
 (OLD.state IN ('PUBLISHED','REMOVED','ESCALATED') OR NOT EXISTS
 (SELECT 1 FROM decision_history d WHERE d.id=NEW.effective_decision_id AND d.submission_id=OLD.id
 AND d.parent_id IS OLD.effective_decision_id AND d.media_sha256=OLD.media_sha256
 AND d.sequence=(SELECT MAX(sequence) FROM decision_history WHERE submission_id=OLD.id)))
 BEGIN SELECT RAISE(ABORT,'invalid effective decision'); END;
CREATE TRIGGER published_reference BEFORE UPDATE OF published_decision_id ON submissions
 WHEN NEW.published_decision_id IS NOT OLD.published_decision_id AND
 (OLD.published_decision_id IS NOT NULL OR NEW.state!='PUBLISHED' OR NEW.published_decision_id IS NOT NEW.effective_decision_id)
 BEGIN SELECT RAISE(ABORT,'invalid publication reference'); END;
"""
for table in ("decision_history", "review_commands", "maintenance_commands"):
    GUARDS += f"""
CREATE TRIGGER {table}_no_update BEFORE UPDATE ON {table}
 BEGIN SELECT RAISE(ABORT,'history is append only'); END;
CREATE TRIGGER {table}_no_delete BEFORE DELETE ON {table}
 BEGIN SELECT RAISE(ABORT,'history is append only'); END;
"""
# REPLACE deletes may bypass DELETE triggers when recursive_triggers is off.
GUARDS += """
CREATE TRIGGER history_no_replace BEFORE INSERT ON decision_history
 WHEN EXISTS(SELECT 1 FROM decision_history WHERE id=NEW.id OR (submission_id=NEW.submission_id AND sequence=NEW.sequence))
 BEGIN SELECT RAISE(ABORT,'history is append only'); END;
CREATE TRIGGER commands_no_replace BEFORE INSERT ON review_commands
 WHEN EXISTS(SELECT 1 FROM review_commands WHERE actor=NEW.actor AND task_id=NEW.task_id AND key_hash=NEW.key_hash)
 BEGIN SELECT RAISE(ABORT,'history is append only'); END;
CREATE TRIGGER maintenance_no_replace BEFORE INSERT ON maintenance_commands
 WHEN EXISTS(SELECT 1 FROM maintenance_commands WHERE id=NEW.id)
 BEGIN SELECT RAISE(ABORT,'history is append only'); END;
"""


EVIDENCE_SCHEMA = """
CREATE TABLE scan_evidence(decision_id TEXT PRIMARY KEY REFERENCES decision_history(id),payload TEXT NOT NULL CHECK(json_valid(payload)));
CREATE TRIGGER evidence_no_update BEFORE UPDATE ON scan_evidence BEGIN SELECT RAISE(ABORT,'evidence is append only'); END;
CREATE TRIGGER evidence_no_delete BEFORE DELETE ON scan_evidence BEGIN SELECT RAISE(ABORT,'evidence is append only'); END;
CREATE TRIGGER evidence_no_replace BEFORE INSERT ON scan_evidence WHEN EXISTS(SELECT 1 FROM scan_evidence WHERE decision_id=NEW.decision_id) BEGIN SELECT RAISE(ABORT,'evidence is append only'); END;
"""


def upgrade_appeals(connection: sqlite3.Connection, *, local: bool = False) -> None:
    """Schema 4: preserve tasks/commands, add immutable one-per-submission appeals."""
    connection.execute("ALTER TABLE review_commands RENAME TO review_commands_v3")
    connection.execute("ALTER TABLE review_tasks RENAME TO review_tasks_v3")
    connection.execute("DROP INDEX active_review")
    tables = HISTORY_SCHEMA[
        HISTORY_SCHEMA.index("CREATE TABLE review_tasks") : HISTORY_SCHEMA.index(
            "CREATE TABLE maintenance_commands"
        )
    ].replace("CHECK(kind='hold')", "CHECK(kind IN ('hold','appeal'))")
    execute_script(connection, tables)
    connection.execute("INSERT INTO review_tasks SELECT * FROM review_tasks_v3")
    connection.execute("INSERT INTO review_commands SELECT * FROM review_commands_v3")
    connection.execute("DROP TABLE review_commands_v3")
    connection.execute("DROP TABLE review_tasks_v3")
    execute_script(
        connection,
        """
CREATE TABLE appeals (
 submission_id TEXT PRIMARY KEY REFERENCES submissions(id),
 rejected_decision_id TEXT NOT NULL REFERENCES decision_history(id),
 task_id TEXT NOT NULL UNIQUE REFERENCES review_tasks(id), actor TEXT NOT NULL,
 key_hash TEXT NOT NULL, fingerprint TEXT NOT NULL, result TEXT NOT NULL,
 created_at REAL NOT NULL
);
""",
    )
    for table, conflict in (
        ("review_commands", "actor=NEW.actor AND task_id=NEW.task_id AND key_hash=NEW.key_hash"),
        ("appeals", "submission_id=NEW.submission_id OR task_id=NEW.task_id"),
    ):
        for operation in ("update", "delete"):
            execute_script(
                connection,
                f"""
CREATE TRIGGER {table}_no_{operation} BEFORE {operation.upper()} ON {table}
 BEGIN SELECT RAISE(ABORT,'history is append only'); END;
""",
            )
        execute_script(
            connection,
            f"""
CREATE TRIGGER {table}_no_replace BEFORE INSERT ON {table}
 WHEN EXISTS(SELECT 1 FROM {table} WHERE {conflict})
 BEGIN SELECT RAISE(ABORT,'history is append only'); END;
""",
        )
    chain = GUARDS[
        GUARDS.index("CREATE TRIGGER history_chain") : GUARDS.index(
            "CREATE TRIGGER effective_guard"
        )
    ]
    held = "p.target='HELD' AND p.reason='MOCK_UNCERTAIN'"
    eligible = (
        held
        if not local
        else "p.target='HELD' AND p.reason='LOCAL_SCORES_UNVALIDATED' AND EXISTS(SELECT 1 FROM scan_evidence e WHERE e.decision_id=p.id)"
    )
    appeal = """p.target='REJECTED' AND EXISTS (
 SELECT 1 FROM review_tasks t JOIN submissions s ON s.id=t.submission_id
 JOIN appeals a ON a.submission_id=s.id AND a.rejected_decision_id=p.id
 WHERE t.id=NEW.task_id AND t.kind='appeal' AND t.status='CLAIMED'
 AND t.assignee=NEW.actor AND t.base_decision_id=p.id AND t.base_revision=s.revision
 AND t.submission_id=NEW.submission_id AND s.state='APPEALED'
 AND t.policy_sha256=NEW.review_policy_sha256 AND t.policy_version=NEW.review_policy_version)"""
    connection.execute("DROP TRIGGER history_chain")
    execute_script(connection, chain.replace(held, f"(({eligible}) OR ({appeal}))"))


def execute_script(connection: sqlite3.Connection, script: str) -> None:
    """Execute a script without executescript's implicit COMMIT."""
    statement = ""
    for line in script.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            connection.execute(statement)
            statement = ""
    if statement.strip():
        raise ValueError("Incomplete schema statement")


LAYER2_SCHEMA = """
CREATE TABLE view_events (
 id TEXT PRIMARY KEY, submission_id TEXT NOT NULL REFERENCES submissions(id),
 published_decision_id TEXT NOT NULL REFERENCES decision_history(id),
 actor TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE layer2_decisions (
 id TEXT PRIMARY KEY, submission_id TEXT NOT NULL REFERENCES submissions(id),
 published_decision_id TEXT NOT NULL REFERENCES decision_history(id),
 sequence INTEGER NOT NULL, parent_id TEXT REFERENCES layer2_decisions(id),
 scenario TEXT NOT NULL CHECK(scenario IN ('approve','hold','reject','error','timeout','escalate')),
 verdict TEXT NOT NULL CHECK(verdict IN ('APPROVE','HOLD','REJECT')),
 action TEXT NOT NULL CHECK(action IN ('RETAIN','REMOVE')), reason TEXT NOT NULL,
 simulated_score REAL, media_sha256 TEXT NOT NULL, actor TEXT NOT NULL,
 policy_version TEXT NOT NULL, model_version TEXT NOT NULL, config_sha256 TEXT NOT NULL,
 routing_config_sha256 TEXT NOT NULL, view_event_count INTEGER NOT NULL CHECK(view_event_count>=0),
 created_at REAL NOT NULL, payload TEXT NOT NULL CHECK(json_valid(payload)),
 UNIQUE(submission_id,sequence)
);
CREATE TABLE layer2_commands (
 actor TEXT NOT NULL, submission_id TEXT NOT NULL REFERENCES submissions(id),
 key_hash TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('view','rescan')),
 fingerprint TEXT NOT NULL, result TEXT NOT NULL,
 PRIMARY KEY(actor,submission_id,key_hash)
);
ALTER TABLE audit_log ADD COLUMN layer2_decision_id TEXT REFERENCES layer2_decisions(id);
CREATE TRIGGER view_event_publication_guard BEFORE INSERT ON view_events
 WHEN NOT EXISTS(SELECT 1 FROM submissions s JOIN decision_history d ON d.id=s.published_decision_id
 WHERE s.id=NEW.submission_id AND s.state='PUBLISHED' AND d.target='APPROVED'
 AND d.id=NEW.published_decision_id AND d.submission_id=s.id)
 BEGIN SELECT RAISE(ABORT,'view event requires published approval'); END;
CREATE TRIGGER layer2_publication_guard BEFORE INSERT ON layer2_decisions
 WHEN NOT EXISTS(SELECT 1 FROM submissions s JOIN decision_history d ON d.id=s.published_decision_id
 WHERE s.id=NEW.submission_id AND s.state='PUBLISHED' AND d.target='APPROVED'
 AND d.id=NEW.published_decision_id AND d.submission_id=s.id AND s.media_sha256=NEW.media_sha256)
 OR NEW.sequence!=COALESCE((SELECT MAX(sequence)+1 FROM layer2_decisions WHERE submission_id=NEW.submission_id),1)
 OR NEW.parent_id IS NOT (SELECT id FROM layer2_decisions WHERE submission_id=NEW.submission_id ORDER BY sequence DESC LIMIT 1)
 OR NEW.view_event_count!=(SELECT count(*) FROM view_events WHERE submission_id=NEW.submission_id AND published_decision_id=NEW.published_decision_id)
 OR (NEW.action='RETAIN' AND NEW.verdict!='APPROVE')
 OR (NEW.action='REMOVE' AND NEW.verdict='APPROVE')
 BEGIN SELECT RAISE(ABORT,'invalid layer2 publication chain'); END;
"""
for _table, _conflict in (
    ("view_events", "id=NEW.id"),
    (
        "layer2_decisions",
        "id=NEW.id OR (submission_id=NEW.submission_id AND sequence=NEW.sequence)",
    ),
    (
        "layer2_commands",
        "actor=NEW.actor AND submission_id=NEW.submission_id AND key_hash=NEW.key_hash",
    ),
):
    for _operation in ("update", "delete"):
        LAYER2_SCHEMA += f"""
CREATE TRIGGER {_table}_no_{_operation} BEFORE {_operation.upper()} ON {_table}
 BEGIN SELECT RAISE(ABORT,'layer2 records are append only'); END;
"""
    LAYER2_SCHEMA += f"""
CREATE TRIGGER {_table}_no_replace BEFORE INSERT ON {_table}
 WHEN EXISTS(SELECT 1 FROM {_table} WHERE {_conflict})
 BEGIN SELECT RAISE(ABORT,'layer2 records are append only'); END;
"""


def backfill(connection: sqlite3.Connection, settings: Settings) -> None:
    """Validate all legacy rows before inserting any reconstructed linkage."""
    connection.row_factory = sqlite3.Row
    rows = connection.execute("SELECT * FROM submissions").fetchall()
    for row in rows:
        media = bytes(row["media"])
        if (
            hashlib.sha256(media).hexdigest() != row["media_sha256"]
            or settings.approved_fixtures.get(row["media_sha256"]) != media
        ):
            raise ValueError("Migration refused invalid fixture storage")
        decision = connection.execute(
            "SELECT * FROM decisions WHERE submission_id=?", (row["id"],)
        ).fetchone()
        expected = {
            "APPROVED": "APPROVED",
            "PUBLISHED": "APPROVED",
            "REMOVED": "APPROVED",
            "HELD": "HELD",
            "REJECTED": "REJECTED",
            "ESCALATED": "ESCALATED",
        }
        if row["state"] in expected:
            if decision is None or decision["target"] != expected[row["state"]]:
                raise ValueError("Migration refused inconsistent decision/state")
        elif row["state"] not in ("RECEIVED", "QUARANTINED", "SCANNING") or decision is not None:
            raise ValueError("Migration refused unsupported legacy state")
        if decision:
            score = decision["simulated_score"]
            if score is not None and (not isinstance(score, (int, float)) or not 0 <= score <= 1):
                raise ValueError("Migration refused invalid score")
            if decision["target"] in ("APPROVED", "REJECTED") and score is None:
                raise ValueError("Migration refused missing decisive score")
            identifier = uuid.uuid5(uuid.NAMESPACE_URL, "airlock-legacy:" + row["id"]).hex
            connection.execute(
                """INSERT INTO decision_history
            (id,submission_id,sequence,source,target,reason,simulated_score,actor,created_at,
             media_sha256,policy_version,model_version,config_sha256,migrated)
            VALUES (?,?,1,'automatic',?,?,?,'worker',?,?,?,?,?,1)""",
                (
                    identifier,
                    row["id"],
                    decision["target"],
                    decision["reason"],
                    score,
                    decision["created_at"],
                    row["media_sha256"],
                    row["policy_version"],
                    row["model_version"],
                    row["config_sha256"],
                ),
            )
            connection.execute(
                "UPDATE submissions SET effective_decision_id=?,published_decision_id=?,revision=1 WHERE id=?",
                (
                    identifier,
                    identifier if row["state"] in ("PUBLISHED", "REMOVED") else None,
                    row["id"],
                ),
            )
    if connection.execute("PRAGMA foreign_key_check").fetchall():
        raise ValueError("Migration refused foreign key violations")


def validate_history(connection: sqlite3.Connection, settings: Settings) -> None:
    """Validate projected state against the complete chain without modifying it."""
    import math

    from airlock.store import Store

    connection.row_factory = sqlite3.Row
    store = object.__new__(Store)
    store.settings = settings
    for row in connection.execute("SELECT * FROM submissions"):
        history = connection.execute(
            "SELECT * FROM decision_history WHERE submission_id=? ORDER BY sequence", (row["id"],)
        ).fetchall()
        parent = None
        for sequence, decision in enumerate(history, 1):
            if (
                decision["sequence"] != sequence
                or decision["parent_id"] != parent
                or any(
                    decision[key] != row[key]
                    for key in ("media_sha256", "policy_version", "model_version", "config_sha256")
                )
                or not math.isfinite(decision["created_at"])
            ):
                raise ValueError("Invalid stored decision chain/provenance")
            parent = decision["id"]
        expected = {
            "APPROVED": "APPROVED",
            "PUBLISHED": "APPROVED",
            "REMOVED": "APPROVED",
            "HELD": "HELD",
            "REJECTED": "REJECTED",
            "ESCALATED": "ESCALATED",
            "APPEALED": "REJECTED",
        }
        if row["state"] in expected:
            if (
                not history
                or row["effective_decision_id"] != parent
                or history[-1]["target"] != expected[row["state"]]
            ):
                raise ValueError("Invalid stored decision projection")
            if (
                row["state"] == "APPEALED"
                and not connection.execute(
                    """SELECT 1 FROM appeals a JOIN review_tasks t ON t.submission_id=a.submission_id
                WHERE a.submission_id=? AND a.rejected_decision_id=? AND a.actor=?
                AND t.kind='appeal' AND t.base_decision_id=a.rejected_decision_id
                AND t.base_revision=? AND t.status IN ('OPEN','CLAIMED')""",
                    (row["id"], parent, row["owner"], row["revision"]),
                ).fetchone()
            ):
                raise ValueError("Invalid stored appeal projection")
        elif (
            row["state"] not in ("RECEIVED", "QUARANTINED", "SCANNING")
            or history
            or row["effective_decision_id"] is not None
        ):
            raise ValueError("Unsupported or inconsistent source state")
        if settings.image_pilot:
            _validate_private_pilot_history(connection, row, history)
        elif row["state"] in ("APPROVED", "PUBLISHED", "REMOVED"):
            try:
                store._approved(connection, row, published=row["state"] in ("PUBLISHED", "REMOVED"))
            except Exception as error:
                raise ValueError("Invalid stored publication evidence") from error
    if connection.execute("PRAGMA foreign_key_check").fetchall():
        raise ValueError("Invalid stored foreign keys")
    if settings.image_pilot:
        _validate_review_training_labels(connection)
    validate_layer2_history(connection)


def _validate_review_training_labels(connection: sqlite3.Connection) -> None:
    from airlock.reviews import REVIEW_TRAINING_LABELS

    seen = set()
    for record in connection.execute("""SELECT c.kind, c.actor, t.id AS task_id, t.assignee,
            t.status, t.submission_id, d.id AS decision_id, d.task_id AS decided_task,
            d.actor AS reviewer, d.source, d.target, d.reason, d.submission_id AS decided_submission,
            json_extract(c.result, '$.id') AS result_task,
            json_extract(c.result, '$.state') AS result_state,
            json_extract(c.result, '$.training_label') AS label
        FROM review_commands c JOIN review_tasks t ON t.id=c.task_id
        LEFT JOIN decision_history d ON d.id=json_extract(c.result, '$.decision_id')
        WHERE json_type(c.result, '$.training_label') IS NOT NULL"""):
        if (
            record["label"] not in REVIEW_TRAINING_LABELS
            or record["kind"] != "decision"
            or record["status"] != "COMPLETED"
            or record["source"] != "human"
            or not record["task_id"] == record["decided_task"] == record["result_task"]
            or not record["actor"] == record["assignee"] == record["reviewer"]
            or record["submission_id"] != record["decided_submission"]
            or record["target"] != record["result_state"]
            or (
                record["reason"] == "BREASTFEEDING_EXCEPTION" and record["label"] != "breastfeeding"
            )
            or record["decision_id"] in seen
        ):
            raise ValueError("Invalid stored review training label")
        seen.add(record["decision_id"])

    approved_labels = {}
    for record in connection.execute("""SELECT a.*, s.owner, d.target, d.source,
            d.submission_id AS decided_submission,
            EXISTS(SELECT 1 FROM audit_log r WHERE r.event='TRAINING_REVEAL'
                AND r.submission_id=a.submission_id AND r.decision_id=a.decision_id
                AND r.actor=a.actor AND r.id<a.id) AS revealed
        FROM audit_log a JOIN submissions s ON s.id=a.submission_id
        LEFT JOIN decision_history d ON d.id=a.decision_id
        WHERE a.event='TRAINING_LABEL' ORDER BY a.id"""):
        labels = json.loads(record["reason_codes"])
        key = (record["decision_id"], record["actor"])
        if (
            not isinstance(labels, list)
            or len(labels) != 1
            or not isinstance(labels[0], str)
            or labels[0] not in REVIEW_TRAINING_LABELS
            or record["owner"] != "author"
            or record["source"] != "automatic"
            or record["target"] != "APPROVED"
            or record["from_state"] != "APPROVED"
            or record["to_state"] != "APPROVED"
            or record["decided_submission"] != record["submission_id"]
            or not record["revealed"]
            or approved_labels.get(key) == labels[0]
        ):
            raise ValueError("Invalid stored approved-image training label")
        approved_labels[key] = labels[0]


def _validate_private_pilot_history(
    connection: sqlite3.Connection, submission: sqlite3.Row, history: list[sqlite3.Row]
) -> None:
    if (
        submission["state"] in ("PUBLISHED", "REMOVED")
        or submission["published_at"] is not None
        or submission["published_decision_id"] is not None
    ):
        raise ValueError("Private image pilot has publication data")
    if not history:
        return
    initial, effective = history[0], history[-1]
    if initial["target"] in ("APPROVED", "REJECTED") and (
        initial["source"] != "automatic"
        or initial["policy_version"] != IMAGE_PILOT_AUTO_POLICY_VERSION
        or (initial["target"], initial["reason"]) not in _IMAGE_PILOT_EXPOSURE_REASONS
        or initial["simulated_score"] is not None
        or not connection.execute(
            "SELECT 1 FROM scan_evidence WHERE decision_id=?", (initial["id"],)
        ).fetchone()
    ):
        raise ValueError("Invalid pilot automatic decision provenance")
    if submission["state"] != "APPROVED":
        return
    if initial["target"] == "APPROVED" and len(history) == 1:
        return
    if effective["source"] == "human" and (
        initial["source"],
        initial["target"],
        initial["reason"],
    ) == ("automatic", "HELD", "LOCAL_SCORES_UNVALIDATED"):
        return
    if (
        initial["target"] == "REJECTED"
        and len(history) == 2
        and effective["source"] == "human"
        and effective["reason"] == "HUMAN_APPEAL_DECISION"
        and connection.execute(
            """SELECT 1 FROM appeals a JOIN review_tasks t ON t.id=a.task_id
            WHERE a.submission_id=? AND a.rejected_decision_id=? AND a.actor=?
              AND t.id=? AND t.submission_id=a.submission_id
              AND t.base_decision_id=a.rejected_decision_id AND t.kind='appeal'
              AND t.status='COMPLETED' AND t.assignee=?
              AND t.policy_version=? AND t.policy_sha256=?""",
            (
                submission["id"],
                initial["id"],
                submission["owner"],
                effective["task_id"],
                effective["actor"],
                effective["review_policy_version"],
                effective["review_policy_sha256"],
            ),
        ).fetchone()
    ):
        return
    raise ValueError("Invalid pilot approval provenance")


def validate_layer2_history(connection: sqlite3.Connection) -> None:
    """Check immutable mock rescan/view chains without reinterpreting the approval."""
    import json
    import math

    for view in connection.execute("""SELECT v.*,s.published_decision_id AS current_publication,
        d.submission_id AS decision_submission,d.target FROM view_events v
        JOIN submissions s ON s.id=v.submission_id JOIN decision_history d ON d.id=v.published_decision_id"""):
        if (
            view["published_decision_id"] != view["current_publication"]
            or view["decision_submission"] != view["submission_id"]
            or view["target"] != "APPROVED"
            or not math.isfinite(view["created_at"])
        ):
            raise ValueError("Invalid recorded demo view provenance")
    previous = {}
    for decision in connection.execute("""SELECT l.*,s.published_decision_id AS current_publication,
        s.media_sha256 AS source_media,s.state AS current_state,d.target AS publication_target,
        d.submission_id AS decision_submission FROM layer2_decisions l
        JOIN submissions s ON s.id=l.submission_id JOIN decision_history d ON d.id=l.published_decision_id
        ORDER BY l.submission_id,l.sequence"""):
        old = previous.get(decision["submission_id"])
        count = connection.execute(
            "SELECT count(*) FROM view_events WHERE submission_id=?", (decision["submission_id"],)
        ).fetchone()[0]
        payload = json.loads(decision["payload"])
        if (
            decision["sequence"] != (old["sequence"] + 1 if old else 1)
            or decision["parent_id"] != (old["id"] if old else None)
            or (old is not None and old["action"] == "REMOVE")
            or decision["published_decision_id"] != decision["current_publication"]
            or decision["decision_submission"] != decision["submission_id"]
            or decision["publication_target"] != "APPROVED"
            or decision["media_sha256"] != decision["source_media"]
            or not math.isfinite(decision["created_at"])
            or not 0 <= decision["view_event_count"] <= count
            or (old is not None and old["view_event_count"] > decision["view_event_count"])
            or (
                decision["action"] == "REMOVE"
                and (
                    decision["current_state"] != "REMOVED" or decision["view_event_count"] != count
                )
            )
            or (decision["action"] == "RETAIN") != (decision["verdict"] == "APPROVE")
            or not isinstance(payload, dict)
            or payload.get("simulation") is not True
            or (
                decision["simulated_score"] is not None
                and (
                    not math.isfinite(decision["simulated_score"])
                    or not 0 <= decision["simulated_score"] <= 1
                )
            )
        ):
            raise ValueError("Invalid mock Layer 2 chain/provenance")
        audit = connection.execute(
            """SELECT * FROM audit_log WHERE layer2_decision_id=?""", (decision["id"],)
        ).fetchall()
        if (
            len(audit) != 1
            or any(
                audit[0][key] != decision[key]
                for key in ("submission_id", "policy_version", "model_version", "config_sha256")
            )
            or decision["reason"] not in json.loads(audit[0]["reason_codes"])
        ):
            raise ValueError("Invalid mock Layer 2 audit binding")
        previous[decision["submission_id"]] = decision


def migrate(settings: Settings, backup: Path) -> dict:
    """Explicit migration to schema 5; caller must stop API/worker writers. Never overwrite backup."""
    path = settings.data_dir / "airlock.sqlite3"
    validate_data_directory(settings.data_dir)
    if not path.is_file():
        raise ValueError("Migration needs an existing DB and distinct backup path")
    if backup.resolve().is_relative_to(settings.data_dir.resolve()):
        raise ValueError("Backup must be outside the data directory")
    connection = sqlite3.connect(path, isolation_level=None, timeout=settings.sqlite_seconds)
    try:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version == CURRENT_SCHEMA:
            return {"schema": CURRENT_SCHEMA, "already_migrated": True}
        if version not in (1, 2, 3, 4):
            raise ValueError("Only schema 1, 2, 3 or 4 can migrate to schema 5")
        # Bind validation and backup to the same read snapshot. Never copy
        # unadmitted media into a new backup, even from a malformed legacy DB.
        connection.execute("BEGIN")
        for media, digest in connection.execute("SELECT media,media_sha256 FROM submissions"):
            content = bytes(media)
            if (
                hashlib.sha256(content).hexdigest() != digest
                or settings.approved_fixtures.get(digest) != content
            ):
                raise ValueError("Migration refused invalid fixture storage before backup")
        backup.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Exclusive creation + restrictive mode; SQLite backup includes committed WAL content.
        descriptor = os.open(
            backup,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        os.close(descriptor)
        with closing(sqlite3.connect(backup)) as destination:
            connection.backup(destination)
        connection.commit()
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("BEGIN EXCLUSIVE")
        try:
            # Refuse a raced writer/migration rather than upgrading beyond our backup.
            with closing(sqlite3.connect(backup)) as saved:
                if list(connection.iterdump()) != list(saved.iterdump()):
                    raise ValueError(
                        "Database changed after backup; stop writers and retry with a new backup"
                    )
            if version == 1:
                execute_script(connection, HISTORY_SCHEMA)
                backfill(connection, settings)
                connection.execute("DROP TABLE decisions")
                execute_script(connection, GUARDS)
            if version < 3:
                execute_script(connection, EVIDENCE_SCHEMA)
            if version < 4:
                upgrade_appeals(connection)
            execute_script(connection, LAYER2_SCHEMA)
            validate_history(connection, settings)
            connection.execute(f"PRAGMA user_version={CURRENT_SCHEMA}")
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        return {
            "schema": CURRENT_SCHEMA,
            "backup_sha256": hashlib.sha256(backup.read_bytes()).hexdigest(),
            "submissions": connection.execute("SELECT count(*) FROM submissions").fetchone()[0],
        }
    finally:
        connection.close()
