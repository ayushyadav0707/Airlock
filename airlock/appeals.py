"""Author-only, idempotent local appeals. A request never approves or publishes."""

import hashlib
import json
import re
import uuid

from airlock.config import Actor
from airlock.domain import State, WorkflowError
from airlock.reviews import Reviews
from airlock.store import Store


class Appeals:
    def __init__(self, store: Store) -> None:
        self.store, self.config = store, store.settings.review

    def request(self, actor: Actor, identifier: str, payload: dict, key: str) -> dict:
        if not self.config.enabled:
            raise WorkflowError("NOT_FOUND", 404)
        if actor.role != "author" or actor not in [a for _, a in self.store.settings.credentials]:
            raise WorkflowError("AUTHOR_REQUIRED", 403)
        if (
            not isinstance(payload, dict)
            or set(payload) != {"base_decision_id", "revision"}
            or not isinstance(payload["base_decision_id"], str)
            or not re.fullmatch(r"[a-f0-9]{32}", payload["base_decision_id"])
            or type(payload["revision"]) is not int
            or payload["revision"] < 0
        ):
            raise WorkflowError("INVALID_APPEAL", 422)
        if (
            not isinstance(key, str)
            or not key.isascii()
            or not 1 <= len(key) <= self.config.limits["max_idempotency_key_characters"]
        ):
            raise WorkflowError("INVALID_IDEMPOTENCY_KEY", 400)
        kh = hashlib.sha256(key.encode()).hexdigest()
        fp = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        with self.store.transaction() as connection:
            row = self.store._row(connection, identifier)
            if row["owner"] != actor.id:
                raise WorkflowError("NOT_FOUND", 404)
            old = connection.execute(
                "SELECT * FROM appeals WHERE submission_id=?", (identifier,)
            ).fetchone()
            if old:
                if old["key_hash"] == kh:
                    if old["fingerprint"] != fp:
                        raise WorkflowError("IDEMPOTENCY_CONFLICT", 409)
                    return json.loads(old["result"])
                raise WorkflowError("APPEAL_ALREADY_REQUESTED", 409)
            self.config.verify_policy()
            decision = connection.execute(
                "SELECT * FROM decision_history WHERE id=? AND submission_id=?",
                (row["effective_decision_id"], identifier),
            ).fetchone()
            if row["state"] != "REJECTED" or not decision or decision["target"] != "REJECTED":
                raise WorkflowError("APPEAL_NOT_AVAILABLE", 409)
            if (
                payload["base_decision_id"] != decision["id"]
                or payload["revision"] != row["revision"]
            ):
                raise WorkflowError("STALE_APPEAL", 409)
            if not self.store.admitted(bytes(row["media"]), row["media_sha256"]):
                raise WorkflowError("STORAGE_INTEGRITY_ERROR", 503)
            self.store._transition(
                connection, identifier, State.APPEALED, "APPEAL_REQUESTED", actor.id
            )
            connection.execute(
                "UPDATE submissions SET revision=revision+1 WHERE id=?", (identifier,)
            )
            task_id = uuid.uuid4().hex
            connection.execute(
                """INSERT INTO review_tasks
                (id,submission_id,kind,base_decision_id,base_revision,policy_version,policy_sha256,status,created_at)
                VALUES(?,?,'appeal',?,?,?,?,'OPEN',?)""",
                (
                    task_id,
                    identifier,
                    decision["id"],
                    row["revision"] + 1,
                    self.config.policy_version,
                    self.config.policy_sha256,
                    self.store.clock(),
                ),
            )
            result = {
                "id": identifier,
                "task_id": task_id,
                "state": "APPEALED",
                "base_decision_id": decision["id"],
                "revision": row["revision"] + 1,
            }
            connection.execute(
                "INSERT INTO appeals VALUES(?,?,?,?,?,?,?,?)",
                (
                    identifier,
                    decision["id"],
                    task_id,
                    actor.id,
                    kh,
                    fp,
                    json.dumps(result, sort_keys=True),
                    self.store.clock(),
                ),
            )
            task = connection.execute(
                "SELECT * FROM review_tasks WHERE id=?", (task_id,)
            ).fetchone()
            Reviews(self.store)._event(connection, task, "APPEAL_TASK_CREATED", actor.id)
            return result
