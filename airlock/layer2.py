"""Operator-triggered mock post-publication checks and recorded demo view events."""

from __future__ import annotations

import hashlib
import json
import math
import re
import uuid

import yaml

from airlock.config import ROOT, Actor, StrictLoader
from airlock.domain import Scenario, State, WorkflowError, mock_decision
from airlock.store import Store


class Layer2:
    def __init__(self, store: Store):
        self.store, self.settings = store, store.settings
        raw = (ROOT / "configs/layer2.yaml").read_bytes()
        value = yaml.load(raw, Loader=StrictLoader)
        if (
            not isinstance(value, dict)
            or set(value)
            != {"schema_version", "mode", "enabled", "policy_version", "model_version"}
            or type(value["schema_version"]) is not int
            or value["schema_version"] != 1
            or value["mode"] != "mock_fixture_only"
            or type(value["enabled"]) is not bool
            or any(
                not isinstance(value[k], str) or not re.fullmatch(r"[a-z0-9-]{1,80}", value[k])
                for k in ("policy_version", "model_version")
            )
        ):
            raise ValueError("Invalid mock Layer 2 configuration")
        self.config, self.config_sha256 = value, hashlib.sha256(raw).hexdigest()

    def actor(self, actor: Actor) -> None:
        if actor.role != "operator" or actor not in [a for _, a in self.settings.credentials]:
            raise WorkflowError("OPERATOR_REQUIRED", 403)
        if not self.config["enabled"]:
            raise WorkflowError("MOCK_LAYER2_DISABLED", 404)
        if (
            self.settings.mode != "framework_mock"
            or not self.settings.mock_scenarios
            or self.settings.detector.enabled
        ):
            raise WorkflowError("MOCK_LAYER2_ONLY", 409)

    def _fixture(self, row) -> None:
        if row["model_version"].startswith("local-"):
            raise WorkflowError("MOCK_LAYER2_ONLY", 409)
        content = bytes(row["media"])
        if (
            hashlib.sha256(content).hexdigest() != row["media_sha256"]
            or self.settings.approved_fixtures.get(row["media_sha256"]) != content
        ):
            raise WorkflowError("MOCK_LAYER2_REQUIRES_ADMITTED_FIXTURE", 409)

    def _now(self, row) -> float:
        value = self.store.clock()
        if (
            type(value) not in (int, float)
            or not math.isfinite(value)
            or value < (row["published_at"] or 0)
        ):
            raise WorkflowError("INVALID_LAYER2_CLOCK", 503)
        return value

    def _command(self, connection, actor, sid, key, kind, payload):
        if (
            not isinstance(key, str)
            or not key.isascii()
            or not 1 <= len(key) <= self.settings.review.limits["max_idempotency_key_characters"]
        ):
            raise WorkflowError("INVALID_IDEMPOTENCY_KEY", 400)
        kh = hashlib.sha256(key.encode()).hexdigest()
        fp = hashlib.sha256(
            json.dumps([kind, payload], sort_keys=True, allow_nan=False).encode()
        ).hexdigest()
        old = connection.execute(
            "SELECT * FROM layer2_commands WHERE actor=? AND submission_id=? AND key_hash=?",
            (actor.id, sid, kh),
        ).fetchone()
        if old and (old["kind"] != kind or old["fingerprint"] != fp):
            raise WorkflowError("IDEMPOTENCY_CONFLICT", 409)
        return kh, fp, json.loads(old["result"]) if old else None

    def _save(self, connection, actor, sid, kh, fp, kind, result):
        connection.execute(
            "INSERT INTO layer2_commands VALUES(?,?,?,?,?,?)",
            (actor.id, sid, kh, kind, fp, json.dumps(result, sort_keys=True)),
        )
        return result

    def _binding(self, row, published_decision_id, revision):
        if (
            not isinstance(published_decision_id, str)
            or not re.fullmatch(r"[a-f0-9]{32}", published_decision_id)
            or type(revision) is not int
            or revision < 0
        ):
            raise WorkflowError("INVALID_LAYER2_BINDING", 422)
        if row["state"] != "PUBLISHED":
            raise WorkflowError("LAYER2_REQUIRES_PUBLISHED", 409)
        if row["published_decision_id"] != published_decision_id or row["revision"] != revision:
            raise WorkflowError("STALE_LAYER2_COMMAND", 409)
        self._fixture(row)

    def _event(self, connection, row, reason, actor, *, rescan=None):
        connection.execute(
            """INSERT INTO audit_log
            (submission_id,event,from_state,to_state,reason_codes,actor,policy_version,model_version,config_sha256,created_at,decision_id,layer2_decision_id)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                row["id"],
                "LAYER2_DECISION" if rescan else "DEMO_VIEW",
                row["state"],
                row["state"],
                json.dumps([reason]),
                actor.id,
                self.config["policy_version"] if rescan else row["policy_version"],
                self.config["model_version"] if rescan else row["model_version"],
                self.config_sha256 if rescan else row["config_sha256"],
                self._now(row),
                row["published_decision_id"],
                rescan,
            ),
        )

    def record_view(
        self, actor: Actor, sid: str, key: str, *, published_decision_id: str, revision: int
    ) -> dict:
        self.actor(actor)
        payload = {"published_decision_id": published_decision_id, "revision": revision}
        with self.store.transaction() as connection:
            row = self.store._row(connection, sid)
            kh, fp, old = self._command(connection, actor, sid, key, "view", payload)
            if old:
                return old
            self._binding(row, published_decision_id, revision)
            self.store._approved(connection, row, published=True)
            identifier = uuid.uuid4().hex
            connection.execute(
                "INSERT INTO view_events VALUES(?,?,?,?,?)",
                (identifier, sid, published_decision_id, actor.id, self._now(row)),
            )
            count = connection.execute(
                "SELECT count(*) FROM view_events WHERE submission_id=?", (sid,)
            ).fetchone()[0]
            self._event(connection, row, "DEMO_VIEW_RECORDED", actor)
            return self._save(
                connection,
                actor,
                sid,
                kh,
                fp,
                "view",
                {
                    "id": sid,
                    "view_event_id": identifier,
                    "recorded_demo_view_events": count,
                    "simulation": True,
                },
            )

    def rescan(
        self,
        actor: Actor,
        sid: str,
        scenario: str | Scenario,
        key: str,
        *,
        published_decision_id: str,
        revision: int,
    ) -> dict:
        self.actor(actor)
        try:
            scenario = Scenario(scenario)
        except (TypeError, ValueError):
            raise WorkflowError("INVALID_LAYER2_SCENARIO", 422) from None
        payload = {
            "scenario": scenario.value,
            "published_decision_id": published_decision_id,
            "revision": revision,
        }
        with self.store.transaction() as connection:
            row = self.store._row(connection, sid)
            kh, fp, old = self._command(connection, actor, sid, key, "rescan", payload)
            if old:
                return old
            self._binding(row, published_decision_id, revision)
            self.store._approved(connection, row, published=True)
            score = None
            if scenario in (Scenario.ERROR, Scenario.TIMEOUT, Scenario.ESCALATE):
                verdict = "HOLD"
                reason = {
                    Scenario.ERROR: "LAYER2_MOCK_ERROR",
                    Scenario.TIMEOUT: "LAYER2_MOCK_TIMEOUT",
                    Scenario.ESCALATE: "LAYER2_MOCK_ESCALATION",
                }[scenario]
            else:
                name = {
                    Scenario.APPROVE: "approve_score",
                    Scenario.REJECT: "reject_score",
                    Scenario.HOLD: "hold_score",
                }[scenario]
                score = self.settings.simulation[name]
                outcome = mock_decision(
                    score,
                    self.settings.simulation["approve_max"],
                    self.settings.simulation["reject_min"],
                )
                verdict = {State.APPROVED: "APPROVE", State.REJECTED: "REJECT", State.HELD: "HOLD"}[
                    outcome.state
                ]
                reason = "LAYER2_" + outcome.reason
            action = "RETAIN" if verdict == "APPROVE" else "REMOVE"
            previous = connection.execute(
                "SELECT id,sequence FROM layer2_decisions WHERE submission_id=? ORDER BY sequence DESC LIMIT 1",
                (sid,),
            ).fetchone()
            count = connection.execute(
                "SELECT count(*) FROM view_events WHERE submission_id=?", (sid,)
            ).fetchone()[0]
            identifier, now = uuid.uuid4().hex, self._now(row)
            evidence = {
                "simulation": True,
                "routing": dict(self.settings.simulation),
                "source_policy_version": row["policy_version"],
                "source_model_version": row["model_version"],
                "source_config_sha256": row["config_sha256"],
            }
            connection.execute(
                """INSERT INTO layer2_decisions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    identifier,
                    sid,
                    published_decision_id,
                    previous["sequence"] + 1 if previous else 1,
                    previous["id"] if previous else None,
                    scenario.value,
                    verdict,
                    action,
                    reason,
                    score,
                    row["media_sha256"],
                    actor.id,
                    self.config["policy_version"],
                    self.config["model_version"],
                    self.config_sha256,
                    self.settings.config_sha256,
                    count,
                    now,
                    json.dumps(evidence, sort_keys=True),
                ),
            )
            if action == "REMOVE":
                self.store._transition(
                    connection, sid, State.REMOVED, reason, actor.id, layer2_decision_id=identifier
                )
            else:
                self._event(connection, row, reason, actor, rescan=identifier)
            connection.execute("UPDATE submissions SET revision=revision+1 WHERE id=?", (sid,))
            result = {
                "id": sid,
                "decision_id": identifier,
                "state": "REMOVED" if action == "REMOVE" else "PUBLISHED",
                "verdict": verdict,
                "reason": reason,
                "action": action,
                "revision": row["revision"] + 1,
                "published_decision_id": published_decision_id,
                "recorded_demo_view_events": count,
                "exposure_before_removal": count if action == "REMOVE" else None,
                "simulation": True,
            }
            return self._save(connection, actor, sid, kh, fp, "rescan", result)

    def history(self, actor: Actor, sid: str) -> dict:
        self.actor(actor)
        with self.store.connection() as connection:
            connection.execute("BEGIN")
            row = self.store._row(connection, sid)
            self._fixture(row)
            decisions = [
                dict(r)
                for r in connection.execute(
                    "SELECT * FROM layer2_decisions WHERE submission_id=? ORDER BY sequence", (sid,)
                )
            ]
            for decision in decisions:
                decision["payload"] = json.loads(decision["payload"])
            count = connection.execute(
                "SELECT count(*) FROM view_events WHERE submission_id=?", (sid,)
            ).fetchone()[0]
            return {
                "id": sid,
                "state": row["state"],
                "revision": row["revision"],
                "published_decision_id": row["published_decision_id"],
                "recorded_demo_view_events": count,
                "decisions": decisions,
                "simulation": True,
                "exposure_note": "Recorded explicit demo events only; not unique viewers, delivered media, human reach or production analytics.",
            }
