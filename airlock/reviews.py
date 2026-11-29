"""Transactional uncertainty-review tasks. No operator override or failure-HOLD approval."""

import hashlib
import hmac
import json
import math
import re
import sqlite3
import unicodedata
import uuid
from typing import Literal, get_args

from airlock.config import Actor
from airlock.domain import Outcome, State, WorkflowError
from airlock.store import Store

ReviewTrainingLabel = Literal[
    "breastfeeding",
    "skin_to_skin",
    "bottle_feeding",
    "holding_baby",
    "swimwear",
    "underwear",
    "visible_exposure",
    "statue_or_sculpture",
    "other",
    "unclear",
]
REVIEW_TRAINING_LABELS = frozenset(get_args(ReviewTrainingLabel))


class Reviews:
    def __init__(self, store: Store):
        self.store, self.settings = store, store.settings
        self.config = self.settings.review

    def actor(self, actor: Actor) -> None:
        if not self.config.enabled:
            raise WorkflowError("NOT_FOUND", 404)
        if actor.role != "reviewer" or actor not in [a for _, a in self.settings.credentials]:
            raise WorkflowError("REVIEWER_REQUIRED", 403)

    def ensure_tasks(self, connection: sqlite3.Connection, *, optional: bool = False) -> None:
        if not self.config.enabled:
            return
        try:
            self.config.verify_policy()
        except WorkflowError:
            if optional:
                return
            raise
        rows = connection.execute(
            """SELECT s.id,s.effective_decision_id,s.revision FROM submissions s
          JOIN decision_history d ON d.id=s.effective_decision_id
          WHERE s.state='HELD' AND d.target='HELD' AND d.reason=?
          AND NOT EXISTS(SELECT 1 FROM review_tasks t WHERE t.submission_id=s.id
            AND t.base_decision_id=d.id)""",
            (self.config.eligible_reason,),
        ).fetchall()
        for row in rows:
            task_id = uuid.uuid4().hex
            connection.execute(
                """INSERT INTO review_tasks
              (id,submission_id,base_decision_id,base_revision,policy_version,policy_sha256,status,created_at)
              VALUES(?,?,?,?,?,?,'OPEN',?)""",
                (
                    task_id,
                    row["id"],
                    row["effective_decision_id"],
                    row["revision"],
                    self.config.policy_version,
                    self.config.policy_sha256,
                    self.store.clock(),
                ),
            )

            task = connection.execute(
                "SELECT * FROM review_tasks WHERE id=?", (task_id,)
            ).fetchone()
            self._event(connection, task, "REVIEW_TASK_CREATED", "worker")

    def _expire(self, connection):
        rows = connection.execute(
            "SELECT * FROM review_tasks WHERE status='CLAIMED' AND expires_at<=?",
            (self.store.clock(),),
        ).fetchall()
        for task in rows:
            connection.execute(
                "UPDATE review_tasks SET status='OPEN',generation=generation+1,capability_hash=NULL,expires_at=NULL WHERE id=?",
                (task["id"],),
            )
            self._event(connection, task, "REVIEW_CLAIM_EXPIRED", "system")

    def _event(self, connection, task, reason, actor, frame_id=None):
        row = self.store._row(connection, task["submission_id"])
        codes = [reason] + (
            ["FRAME_" + frame_id, "GENERATION_" + str(task["generation"])]
            if frame_id is not None
            else []
        )
        encoded = json.dumps(codes)
        # Repeated previews of the same frame/assignment do not grow the audit
        # indefinitely. A fresh assignment has a new generation and its own row.
        if (
            reason == "REVIEW_PREVIEW"
            and connection.execute(
                "SELECT 1 FROM audit_log WHERE task_id=? AND actor=? AND reason_codes=?",
                (task["id"], actor, encoded),
            ).fetchone()
        ):
            return
        connection.execute(
            """INSERT INTO audit_log(submission_id,event,from_state,to_state,reason_codes,actor,
          policy_version,model_version,config_sha256,created_at,task_id,review_policy_version,review_policy_sha256) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                row["id"],
                "REVIEW_ACCESS"
                if reason in ("REVIEW_INSPECTION", "REVIEW_PREVIEW", "REVIEW_REVEAL")
                else "REVIEW_TASK",
                row["state"],
                row["state"],
                encoded,
                actor,
                row["policy_version"],
                row["model_version"],
                row["config_sha256"],
                self.store.clock(),
                task["id"],
                task["policy_version"],
                task["policy_sha256"],
            ),
        )

    def _task(self, connection, identifier, actor):
        self.actor(actor)
        task = connection.execute(
            """SELECT t.*,s.owner,s.state,s.revision,s.effective_decision_id,s.config_sha256,d.reason AS base_reason,
            d.actor AS base_actor,d.source AS base_source,d.target AS base_target
          FROM review_tasks t JOIN submissions s ON s.id=t.submission_id
          JOIN decision_history d ON d.id=t.base_decision_id WHERE t.id=?""",
            (identifier,),
        ).fetchone()
        if (
            task is None
            or task["state"] == "ESCALATED"
            or self.config.people[actor.id] == self.config.people.get(task["owner"], task["owner"])
            or (
                task["kind"] == "appeal"
                and task["base_source"] == "human"
                and self.config.people[actor.id]
                == self.config.people.get(task["base_actor"], task["base_actor"])
            )
        ):
            raise WorkflowError("NOT_FOUND", 404)
        return task

    def _eligible(self, task):
        self.config.verify_policy()
        if (
            not (
                (
                    task["kind"] == "hold"
                    and task["state"] == "HELD"
                    and task["base_reason"] == self.config.eligible_reason
                )
                or (
                    task["kind"] == "appeal"
                    and task["state"] == "APPEALED"
                    and task["base_target"] == "REJECTED"
                )
            )
            or task["revision"] != task["base_revision"]
            or task["effective_decision_id"] != task["base_decision_id"]
        ):
            raise WorkflowError("NOT_FOUND", 404)
        if (
            task["policy_sha256"] != self.config.policy_sha256
            or task["policy_version"] != self.config.policy_version
        ):
            raise WorkflowError("REVIEW_POLICY_CHANGED", 409)

    def _capability(self, capability):
        if not isinstance(capability, str) or not re.fullmatch(r"[0-9a-f]{64}", capability):
            raise WorkflowError("INVALID_CLAIM", 400)
        return hashlib.sha256(capability.encode()).hexdigest()

    def _live(self, task, actor, capability):
        self._eligible(task)
        digest = self._capability(capability)
        if (
            task["status"] != "CLAIMED"
            or task["assignee"] != actor.id
            or task["expires_at"] <= self.store.clock()
            or not hmac.compare_digest(task["capability_hash"] or "", digest)
        ):
            raise WorkflowError("NOT_FOUND", 404)

    def _command(self, connection, task, actor, key, kind, payload):
        if (
            not isinstance(key, str)
            or not key.isascii()
            or not 1 <= len(key) <= self.config.limits["max_idempotency_key_characters"]
        ):
            raise WorkflowError("INVALID_IDEMPOTENCY_KEY", 400)
        key_hash = hashlib.sha256(key.encode()).hexdigest()
        fingerprint = hashlib.sha256(
            json.dumps([kind, payload], sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        old = connection.execute(
            "SELECT * FROM review_commands WHERE actor=? AND task_id=? AND key_hash=?",
            (actor.id, task["id"], key_hash),
        ).fetchone()
        if old and (old["fingerprint"] != fingerprint or old["kind"] != kind):
            raise WorkflowError("IDEMPOTENCY_CONFLICT", 409)
        return key_hash, fingerprint, json.loads(old["result"]) if old else None

    def _save(self, connection, task, actor, key_hash, fingerprint, kind, result):
        connection.execute(
            "INSERT INTO review_commands VALUES(?,?,?,?,?,?)",
            (actor.id, task["id"], key_hash, kind, fingerprint, json.dumps(result, sort_keys=True)),
        )
        return result

    def queue(self, actor: Actor, limit: int | None = None, cursor: str | None = None):
        self.actor(actor)
        limit = self.config.limits["queue_default_page"] if limit is None else limit
        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or not 1 <= limit <= self.config.limits["queue_max_page"]
        ):
            raise WorkflowError("INVALID_PAGE", 422)
        after = (-1.0, "")
        if cursor:
            if len(cursor) > 200:
                raise WorkflowError("INVALID_CURSOR", 422)
            try:
                values = json.loads(cursor)
                if (
                    not isinstance(values, list)
                    or len(values) != 2
                    or type(values[0]) not in (float, int)
                    or not isinstance(values[1], str)
                    or len(values[1]) > 32
                ):
                    raise ValueError
                after = (float(values[0]), values[1])
                if not math.isfinite(after[0]):
                    raise ValueError
            except (ValueError, TypeError, OverflowError):
                raise WorkflowError("INVALID_CURSOR", 422) from None
        with self.store.transaction() as connection:
            self.ensure_tasks(connection)
            self._expire(connection)
            owners = [
                owner
                for owner, person in self.config.people.items()
                if person == self.config.people[actor.id]
            ]
            placeholders = ",".join("?" for _ in owners)
            rows = connection.execute(
                f"""SELECT t.* FROM review_tasks t JOIN submissions s ON s.id=t.submission_id
              JOIN decision_history d ON d.id=t.base_decision_id
              WHERE t.status='OPEN' AND (
               (t.kind='hold' AND s.state='HELD' AND d.reason=?) OR
               (t.kind='appeal' AND s.state='APPEALED' AND d.target='REJECTED'
                AND NOT(d.source='human' AND d.actor IN ({placeholders}))))
              AND t.base_decision_id=s.effective_decision_id AND t.base_revision=s.revision AND t.policy_sha256=?
              AND s.owner NOT IN ({placeholders}) AND (t.created_at,t.id)>(?,?)
              ORDER BY t.created_at,t.id LIMIT ?""",
                (
                    self.config.eligible_reason,
                    *owners,
                    self.config.policy_sha256,
                    *owners,
                    *after,
                    limit + 1,
                ),
            ).fetchall()
            page = rows[:limit]
            return {
                "simulation": not self.settings.detector.enabled,
                "items": [
                    {
                        "id": row["id"],
                        "generation": row["generation"],
                        "kind": row["kind"],
                        "reason": "APPEAL_REQUESTED"
                        if row["kind"] == "appeal"
                        else self.config.eligible_reason,
                        "created_at": row["created_at"],
                    }
                    for row in page
                ],
                "next_cursor": json.dumps([page[-1]["created_at"], page[-1]["id"]])
                if len(rows) > limit
                else None,
            }

    def claim(self, actor, identifier, generation, capability, key):
        self.actor(actor)
        digest = self._capability(capability)
        with self.store.transaction() as connection:
            self._expire(connection)
            task = self._task(connection, identifier, actor)
            kh, fp, old = self._command(connection, task, actor, key, "claim", [generation, digest])
            if old:
                self._live(task, actor, capability)
                if old["generation"] != task["generation"]:
                    raise WorkflowError("STALE_CLAIM", 409)
                return old
            self._eligible(task)
            if task["status"] != "OPEN" or task["generation"] != generation:
                raise WorkflowError("STALE_CLAIM", 409)
            count = connection.execute(
                "SELECT count(*) FROM review_tasks WHERE status='CLAIMED' AND assignee=? AND expires_at>?",
                (actor.id, self.store.clock()),
            ).fetchone()[0]
            if count >= self.config.limits["max_active_claims_per_reviewer"]:
                raise WorkflowError("CLAIM_LIMIT", 409)
            expiry = self.store.clock() + self.config.limits["claim_seconds"]
            connection.execute(
                "UPDATE review_tasks SET status='CLAIMED',generation=generation+1,assignee=?,capability_hash=?,expires_at=? WHERE id=?",
                (actor.id, digest, expiry, identifier),
            )
            self._event(connection, task, "REVIEW_CLAIMED", actor.id)
            result = {
                "id": identifier,
                "generation": generation + 1,
                "kind": task["kind"],
                "expires_at": expiry,
                "base_decision_id": task["base_decision_id"],
                "revision": task["revision"],
                "simulation": not self.settings.detector.enabled,
            }
            return self._save(connection, task, actor, kh, fp, "claim", result)

    def inspect(self, actor, identifier, capability):
        with self.store.transaction() as connection:
            task = self._task(connection, identifier, actor)
            self._live(task, actor, capability)
            media = self._media(connection, task)
            history = connection.execute(
                "SELECT * FROM decision_history WHERE submission_id=? ORDER BY sequence",
                (task["submission_id"],),
            ).fetchall()
            evidence = self._scan_evidence(connection, task["submission_id"])
            self._event(connection, task, "REVIEW_INSPECTION", actor.id)
            return {
                "id": identifier,
                "generation": task["generation"],
                "kind": task["kind"],
                "revision": task["revision"],
                "base_decision_id": task["base_decision_id"],
                "expires_at": task["expires_at"],
                "policy_version": task["policy_version"],
                "policy_sha256": task["policy_sha256"],
                "simulation": not self.settings.detector.enabled,
                "history": [dict(row) for row in history],
                "cutoffs": dict(self.settings.simulation)
                if not self.settings.detector.enabled
                and history[0]["config_sha256"] == self.settings.config_sha256
                else None,
                "frames": [row["id"] for row in evidence["frames"]]
                if evidence and "frames" in evidence
                else ["fixture"],
                "evidence": None if self.settings.image_pilot else evidence,
                "note_limit": self.config.limits["max_note_utf8_bytes"],
                "breastfeeding_exception_available": self._breastfeeding_exception_available(
                    task, evidence, media
                ),
            }

    @staticmethod
    def _scan_evidence(connection, submission_id):
        row = connection.execute(
            "SELECT e.payload FROM scan_evidence e JOIN decision_history d ON d.id=e.decision_id WHERE d.submission_id=? ORDER BY d.sequence LIMIT 1",
            (submission_id,),
        ).fetchone()
        return json.loads(row["payload"]) if row else None

    def _breastfeeding_exception_available(self, task: sqlite3.Row, evidence, media: bytes) -> bool:
        if self.settings.exposure is None or task["base_reason"] == "EXPOSURE_DETECTED":
            return False
        if not self.settings.image_pilot:
            return True

        from airlock.local_detector import exposure_decision, validated_exposure_evidence

        # The exception cannot clear a distinct exposure finding. Validate the
        # original scan profile even if the pilot's current routing mode changed.
        try:
            profile = self.settings.image_pilot_profile(task["config_sha256"])
            checked = validated_exposure_evidence(
                evidence, profile, hashlib.sha256(media).hexdigest()
            )
        except ValueError:
            return False
        return exposure_decision(checked)[0] != State.REJECTED

    def _media(self, connection, task):
        row = self.store._row(connection, task["submission_id"])
        content = bytes(row["media"])
        if not self.store.admitted(content, row["media_sha256"]):
            raise WorkflowError("STORAGE_INTEGRITY_ERROR", 503)
        return content

    def _approved_training_sample(self, connection, submission_id: str, actor: Actor):
        self.actor(actor)
        if not self.settings.image_pilot:
            raise WorkflowError("NOT_FOUND", 404)
        row = connection.execute(
            """SELECT s.id AS submission_id,s.id,s.owner,s.effective_decision_id,
                   s.policy_version,s.model_version,s.config_sha256
               FROM submissions s JOIN decision_history d ON d.id=s.effective_decision_id
               WHERE s.id=? AND s.owner='author' AND s.state='APPROVED'
                   AND d.target='APPROVED' AND d.source='automatic'""",
            (submission_id,),
        ).fetchone()
        if row is None or self.config.people[actor.id] == self.config.people.get(
            row["owner"], row["owner"]
        ):
            raise WorkflowError("NOT_FOUND", 404)
        return row

    @staticmethod
    def _training_event(connection, sample, actor: Actor, event: str):
        return connection.execute(
            """SELECT id,reason_codes FROM audit_log
               WHERE submission_id=? AND decision_id=? AND actor=? AND event=?
               ORDER BY id DESC LIMIT 1""",
            (sample["id"], sample["effective_decision_id"], actor.id, event),
        ).fetchone()

    def approved_training_media(self, actor: Actor, submission_id: str) -> bytes:
        with self.store.connection() as connection:
            connection.execute("BEGIN")
            sample = self._approved_training_sample(connection, submission_id, actor)
            return self._media(connection, sample)

    def record_approved_training_reveal(self, actor: Actor, submission_id: str) -> dict[str, str]:
        with self.store.transaction() as connection:
            sample = self._approved_training_sample(connection, submission_id, actor)
            if not self._training_event(connection, sample, actor, "TRAINING_REVEAL"):
                self.store._audit(
                    connection,
                    sample,
                    State.APPROVED,
                    State.APPROVED,
                    "TRAINING_IMAGE_REVEALED",
                    actor.id,
                    event="TRAINING_REVEAL",
                )
            saved = self._training_event(connection, sample, actor, "TRAINING_LABEL")
            if saved is None:
                return {}
            return {
                "X-Airlock-Training-Label": json.loads(saved["reason_codes"])[0],
                "X-Airlock-Training-Label-Version": str(saved["id"]),
            }

    def label_approved_training_sample(
        self,
        actor: Actor,
        submission_id: str,
        label: ReviewTrainingLabel,
        label_version: int | None = None,
    ) -> dict:
        if not isinstance(label, str) or label not in REVIEW_TRAINING_LABELS:
            raise WorkflowError("INVALID_TRAINING_LABEL", 422)
        with self.store.transaction() as connection:
            sample = self._approved_training_sample(connection, submission_id, actor)
            if not self._training_event(connection, sample, actor, "TRAINING_REVEAL"):
                raise WorkflowError("TRAINING_LABEL_REQUIRES_REVEAL", 422)
            saved = self._training_event(connection, sample, actor, "TRAINING_LABEL")
            if saved is None or json.loads(saved["reason_codes"]) != [label]:
                if saved and label_version is None:
                    raise WorkflowError("TRAINING_LABEL_ALREADY_SAVED", 409)
                if label_version is not None and (saved is None or saved["id"] != label_version):
                    raise WorkflowError("STALE_TRAINING_LABEL", 409)
                self.store._audit(
                    connection,
                    sample,
                    State.APPROVED,
                    State.APPROVED,
                    label,
                    actor.id,
                    event="TRAINING_LABEL",
                )
            return {"id": submission_id, "training_label": label, "state": State.APPROVED.value}

    def rendition(
        self, actor, identifier, capability, kind, key=None, frame_id="fixture", *, rendered=False
    ):
        if kind not in ("preview", "reveal"):
            raise WorkflowError("NOT_FOUND", 404)
        with self.store.transaction() as connection:
            task = self._task(connection, identifier, actor)
            self._live(task, actor, capability)
            media = self._media(connection, task)
            proxy_hash = None
            if hashlib.sha256(media).hexdigest() in self.settings.video.fixtures:
                evidence = connection.execute(
                    "SELECT e.payload FROM scan_evidence e JOIN decision_history d ON d.id=e.decision_id WHERE d.submission_id=? ORDER BY d.sequence LIMIT 1",
                    (task["submission_id"],),
                ).fetchone()
                evidence = json.loads(evidence["payload"]) if evidence else {}
                if frame_id not in [row["id"] for row in evidence.get("frames", [])]:
                    raise WorkflowError("NOT_FOUND", 404)
                proxy_hash = evidence.get("proxy_sha256")
                if not isinstance(proxy_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", proxy_hash):
                    raise WorkflowError("RENDITION_INTEGRITY_ERROR", 503)
            elif frame_id != "fixture":
                raise WorkflowError("NOT_FOUND", 404)

            if kind == "reveal":
                kh, fp, old = self._command(
                    connection,
                    task,
                    actor,
                    key,
                    "reveal",
                    [self._capability(capability), frame_id],
                )
                if rendered and not old:
                    self._save(connection, task, actor, kh, fp, "reveal", {"frame_id": frame_id})
            if rendered and (kind == "preview" or not old):
                self._event(
                    connection,
                    task,
                    "REVIEW_REVEAL" if kind == "reveal" else "REVIEW_PREVIEW",
                    actor.id,
                    frame_id=frame_id,
                )
            return {"media": media, "expected_proxy_sha256": proxy_hash}

    def resolve(self, actor, identifier, capability, key, payload, *, release=False):
        self.actor(actor)
        digest = self._capability(capability)
        with self.store.transaction() as connection:
            task = self._task(connection, identifier, actor)
            kh, fp, old = self._command(
                connection,
                task,
                actor,
                key,
                "release" if release else "decision",
                [payload, digest],
            )
            if old:
                if task["assignee"] != actor.id or task["generation"] != payload["generation"]:
                    raise WorkflowError("NOT_FOUND", 404)
                if task["status"] not in ("COMPLETED", "OPEN"):
                    raise WorkflowError("NOT_FOUND", 404)
                return old
            self._live(task, actor, capability)
            if (
                task["generation"] != payload["generation"]
                or task["revision"] != payload["revision"]
            ):
                raise WorkflowError("STALE_REVIEW", 409)
            if release:
                connection.execute(
                    "UPDATE review_tasks SET status='OPEN',capability_hash=NULL,expires_at=NULL WHERE id=?",
                    (identifier,),
                )
                self._event(connection, task, "REVIEW_RELEASED", actor.id)
                result = {"id": identifier, "state": task["state"], "released": True}
            else:
                media = self._media(connection, task)
                if payload["base_decision_id"] != task["base_decision_id"]:
                    raise WorkflowError("STALE_REVIEW", 409)
                note = payload.get("note", "").replace("\r\n", "\n").replace("\r", "\n")
                try:
                    note_bytes = note.encode("utf-8")
                except UnicodeError:
                    raise WorkflowError("INVALID_NOTE", 422) from None
                if len(note_bytes) > self.config.limits["max_note_utf8_bytes"] or any(
                    unicodedata.category(c) in ("Cc", "Cf") and c not in "\n\t" for c in note
                ):
                    raise WorkflowError("INVALID_NOTE", 422)
                target = {"APPROVE": State.APPROVED, "REJECT": State.REJECTED}.get(
                    payload["verdict"]
                )
                selected_reason = payload["reason"]
                breastfeeding = selected_reason == "BREASTFEEDING_EXCEPTION"
                training_label = payload.get("training_label")
                if target is None or (
                    selected_reason != "HUMAN_DECISION"
                    and not (
                        breastfeeding
                        and target == State.APPROVED
                        and self._breastfeeding_exception_available(
                            task, self._scan_evidence(connection, task["submission_id"]), media
                        )
                    )
                ):
                    raise WorkflowError("INVALID_REVIEW_DECISION", 422)
                if training_label is not None:
                    if (
                        not self.settings.image_pilot
                        or not isinstance(training_label, str)
                        or training_label not in REVIEW_TRAINING_LABELS
                        or (breastfeeding and training_label != "breastfeeding")
                    ):
                        raise WorkflowError("INVALID_TRAINING_LABEL", 422)
                    reveal_event = json.dumps(
                        ["REVIEW_REVEAL", "FRAME_fixture", f"GENERATION_{task['generation']}"]
                    )
                    if not connection.execute(
                        "SELECT 1 FROM audit_log WHERE task_id=? AND actor=? AND reason_codes=?",
                        (identifier, actor.id, reveal_event),
                    ).fetchone():
                        raise WorkflowError("TRAINING_LABEL_REQUIRES_REVEAL", 422)
                reason = selected_reason
                if task["kind"] == "appeal" and not breastfeeding:
                    reason = "HUMAN_APPEAL_DECISION"
                decision = self.store.append_decision(
                    connection,
                    task["submission_id"],
                    Outcome(target, reason),
                    "human",
                    actor.id,
                    task_id=identifier,
                    review_version=self.config.policy_version,
                    review_hash=self.config.policy_sha256,
                    note=note or None,
                )
                self.store._transition(connection, task["submission_id"], target, reason, actor.id)
                connection.execute(
                    "UPDATE review_tasks SET status='COMPLETED',capability_hash=NULL,expires_at=NULL,completed_at=? WHERE id=?",
                    (self.store.clock(), identifier),
                )
                self._event(connection, task, "REVIEW_COMPLETED", actor.id)
                result = {
                    "id": identifier,
                    "decision_id": decision,
                    "revision": task["revision"] + 1,
                    "state": target.value,
                    "simulation": not self.settings.detector.enabled,
                }
                if training_label is not None:
                    result["training_label"] = training_label
            return self._save(
                connection, task, actor, kh, fp, "release" if release else "decision", result
            )
