"""Isolated admitted-fixture practice store. Never reads detectors or moderation stores."""

from __future__ import annotations

import hashlib
import io
import json
import random
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import yaml
from PIL import Image, ImageFilter

from airlock.config import StrictLoader
from scripts.labeling_rehearsal import RULES, safe_path, validate_records
from scripts.phase0 import held_out_sources_from_gate
from scripts.validation_prep import ROOT, encoded, load_json, prepare
from scripts.validation_prep import configuration as prep_configuration


class LabelError(ValueError):
    def __init__(self, code: str, status: int = 409):
        self.code, self.status = code, status
        super().__init__(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def settings() -> dict:
    raw = (ROOT / "configs/labeling_workspace.yaml").read_bytes()
    value = yaml.load(raw, Loader=StrictLoader)
    fields = {
        "schema_version",
        "mode",
        "seed",
        "minimum_gap_days",
        "max_events",
        "max_database_bytes",
        "max_request_bytes",
        "max_fixture_bytes",
        "preview_edge",
        "preview_blur_radius",
        "default_port",
    }
    if not isinstance(value, dict) or set(value) != fields:
        raise LabelError("INVALID_CONFIG")
    if (
        type(value["schema_version"]) is not int
        or value["schema_version"] != 1
        or value["mode"] != "admitted_fixture_practice_only"
    ):
        raise LabelError("PRACTICE_ONLY")
    limits = {
        "seed": (0, 2**32 - 1),
        "minimum_gap_days": (14, 14),
        "max_events": (32, 512),
        "max_database_bytes": (65536, 4194304),
        "max_request_bytes": (128, 4096),
        "max_fixture_bytes": (1024, 65536),
        "preview_edge": (1, 12),
        "preview_blur_radius": (1, 12),
        "default_port": (1024, 65535),
    }
    for key, (low, high) in limits.items():
        if type(value[key]) is not int or not low <= value[key] <= high:
            raise LabelError("INVALID_CONFIG")
    return {**value, "sha256": sha(raw)}


def utc(value: str) -> datetime:
    try:
        result = datetime.fromisoformat(value)
    except (ValueError, TypeError):
        raise LabelError("INVALID_TIME") from None
    if result.tzinfo != timezone.utc or result.isoformat() != value:
        raise LabelError("INVALID_TIME")
    return result


def fixture_context(config: dict) -> tuple[dict, dict]:
    source = ROOT / "tests/fixtures/phase0_colors/inventory.json"
    prep = prep_configuration()
    rows = load_json(source, prep["max_metadata_bytes"])
    prepare(rows, rows, held_out_sources_from_gate(ROOT / "configs/evidence_gates.yaml"), prep)
    media = {}
    inventory = []
    for number, row in enumerate(sorted(rows, key=lambda r: r["item_id"]), 1):
        path = source.parent / row["fixture_path"]
        if path.parent != source.parent or path.suffix != ".ppm":
            raise LabelError("INVALID_FIXTURE_PATH")
        safe_path(path)
        with path.open("rb") as stream:
            raw = stream.read(config["max_fixture_bytes"] + 1)
        if len(raw) > config["max_fixture_bytes"] or sha(raw) != row["media_sha256"]:
            raise LabelError("FIXTURE_HASH_MISMATCH")
        identifier = f"item-{number:03d}"
        media[identifier] = raw
        inventory.append({"item_id": identifier, "media_sha256": sha(raw)})
    orders = {}
    for number in (1, 2):
        order = sorted(media)
        random.Random(config["seed"] + number).shuffle(order)
        orders[f"pass{number}"] = order
    return {
        "schema_version": 1,
        "mode": config["mode"],
        "actor": "local-fixture-practice",
        "config_sha256": config["sha256"],
        "inventory": inventory,
        "orders": orders,
        "source_inventory_sha256": sha(source.read_bytes()),
        "instructions": {
            name: sha((ROOT / name).read_bytes())
            for name in ("docs/CONTENT_POLICY.md", "docs/LABELING_GUIDE.md")
        },
        "study_authorized": False,
        "canonical_instruction_commits": None,
    }, media


def initial_state(context: dict) -> dict:
    return {
        "context": context,
        "phase": "ready",
        "records": {"pass1": {}, "pass2": {}},
        "revealed": set(),
        "seals": {},
        "final_records": {},
        "exposures": {},
        "last_at": None,
        "commands": {},
    }


def item_at(state: dict) -> str | None:
    phase = state["phase"]
    if phase in ("pass1", "pass2"):
        return next(
            (x for x in state["context"]["orders"][phase] if x not in state["records"][phase]), None
        )
    if phase == "adjudication":
        return next(
            (
                x["item_id"]
                for x in state["context"]["inventory"]
                if x["item_id"] not in state["final_records"]
            ),
            None,
        )
    return None


def is_invalid(state: dict, identifier: str) -> bool:
    final = state["seals"].get("final")
    return any(
        final is None or utc(at) <= utc(final["manifest"]["sealed_at"])
        for at in state["exposures"].get(identifier, [])
    )


def seal_value(state: dict, phase: str, at: str) -> dict:
    records = (
        list(state["final_records"].values())
        if phase == "final"
        else [state["records"][phase][x] for x in state["context"]["orders"][phase]]
    )
    if phase == "final":
        records = [dict(record) for record in records]
        for record in records:
            if is_invalid(state, record["item_id"]):
                record.update(
                    label=None,
                    policy_rule=[],
                    validity_status="pending_unexposed_remediation",
                    adjudication_status="unresolved",
                )
    payload = {"phase": phase, "records": records, "context_sha256": sha(encoded(state["context"]))}
    manifest = {
        "seal_id": f"fixture-{phase}",
        "phase": phase,
        "sealed_at": at,
        "actor": state["context"]["actor"],
        "payload_sha256": sha(encoded(payload)),
        "payload_bytes": len(encoded(payload)),
        "instructions": state["context"]["instructions"],
    }
    return {"payload": payload, "manifest": manifest, "seal_sha256": sha(encoded(manifest))}


def apply(state: dict, event: dict, config: dict) -> None:
    if set(event) != {"kind", "at", "payload", "command_id", "previous_sha256", "phase"}:
        raise LabelError("INVALID_EVENT")
    if event["phase"] != state["phase"]:
        raise LabelError("EVENT_PHASE_MISMATCH")
    at = utc(event["at"])
    if state["last_at"] is not None and at < utc(state["last_at"]):
        raise LabelError("CLOCK_MOVED_BACKWARDS")
    kind, payload = event["kind"], event["payload"]
    phase, current = state["phase"], item_at(state)
    if kind == "start":
        if payload != {} or phase not in ("ready", "waiting"):
            raise LabelError("PASS_NOT_AVAILABLE")
        if phase == "waiting":
            if at < utc(state["seals"]["pass1"]["manifest"]["sealed_at"]) + timedelta(
                days=config["minimum_gap_days"]
            ):
                raise LabelError("PASS2_GAP_NOT_ELAPSED")
            state["phase"] = "pass2"
        else:
            state["phase"] = "pass1"
    elif kind in ("preview", "reveal"):
        if payload != {"item_id": current} or current is None:
            raise LabelError("CURRENT_ITEM_REQUIRED")
        if kind == "reveal":
            state["revealed"].add((phase, current))
    elif kind == "record":
        if phase not in ("pass1", "pass2") or current is None:
            raise LabelError("PASS_NOT_ACTIVE")
        try:
            validate_records([payload], [current])
        except (ValueError, TypeError):
            raise LabelError("INVALID_SCORE_FREE_RECORD", 422) from None
        if payload["viewing_complete"] and (phase, current) not in state["revealed"]:
            raise LabelError("EXPLICIT_REVEAL_REQUIRED")
        if is_invalid(state, current) and not payload["skipped"]:
            raise LabelError("EXPOSED_ITEM_MUST_REMAIN_NULL")
        state["records"][phase][current] = payload
    elif kind == "seal":
        if phase not in ("pass1", "pass2", "adjudication") or current is not None:
            raise LabelError("PASS_INCOMPLETE")
        name = "final" if phase == "adjudication" else phase
        if payload != seal_value(state, name, event["at"]):
            raise LabelError("SEAL_MISMATCH")
        state["seals"][name] = payload
        state["phase"] = {"pass1": "waiting", "pass2": "adjudication", "final": "complete"}[name]
    elif kind == "exposure":
        if not isinstance(payload, dict) or set(payload) != {"item_id", "occurred_at"}:
            raise LabelError("INVALID_EXPOSURE", 422)
        identifier = payload["item_id"]
        if (
            identifier not in {x["item_id"] for x in state["context"]["inventory"]}
            or utc(payload["occurred_at"]) > at
        ):
            raise LabelError("INVALID_EXPOSURE", 422)
        state["exposures"].setdefault(identifier, []).append(payload["occurred_at"])
    elif kind == "adjudicate":
        if (
            phase != "adjudication"
            or current is None
            or not isinstance(payload, dict)
            or set(payload) != {"item_id", "label", "policy_rule", "viewing_complete"}
            or payload["item_id"] != current
        ):
            raise LabelError("INVALID_ADJUDICATION", 422)
        label, rules = payload["label"], payload["policy_rule"]
        if (
            label not in (None, "ALLOW", "VIOLATION")
            or type(payload["viewing_complete"]) is not bool
            or not isinstance(rules, list)
            or any(not isinstance(x, str) or x not in RULES for x in rules)
            or len(set(rules)) != len(rules)
        ):
            raise LabelError("INVALID_ADJUDICATION", 422)
        a, b = (state["records"][p][current] for p in ("pass1", "pass2"))
        forced_null = (
            is_invalid(state, current)
            or a["skipped"]
            or b["skipped"]
            or not a["viewing_complete"]
            or not b["viewing_complete"]
        )
        matched = a["label"] is not None and a["label"] == b["label"]
        if (forced_null and label is not None) or (
            not forced_null and matched and label != a["label"]
        ):
            raise LabelError("INVALID_FINAL_LABEL")
        if label is not None and (
            not rules
            or not payload["viewing_complete"]
            or (phase, current) not in state["revealed"]
        ):
            raise LabelError("FINAL_LABEL_REQUIRES_VIEW_AND_RULE")
        if label is None and rules:
            raise LabelError("NULL_LABEL_CANNOT_ASSERT_RULE")
        state["final_records"][current] = {
            **payload,
            "validity_status": "pending_unexposed_remediation"
            if is_invalid(state, current)
            else "valid",
            "adjudication_status": "unresolved"
            if label is None
            else "agreed"
            if matched
            else "resolved_by_adjudication",
            "initial_disagreement": a["label"] != b["label"]
            if a["label"] is not None and b["label"] is not None
            else None,
        }
    else:
        raise LabelError("UNKNOWN_EVENT")
    state["last_at"] = event["at"]


class LabelStore:
    def __init__(self, directory: Path, *, clock: Callable[[], datetime] | None = None):
        self.config = settings()
        self.context, self.media = fixture_context(self.config)
        self.instructions = {
            "policy": (ROOT / "docs/CONTENT_POLICY.md").read_text(encoding="utf8"),
            "guide": (ROOT / "docs/LABELING_GUIDE.md").read_text(encoding="utf8"),
        }
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.directory = directory.absolute()
        safe_path(self.directory)
        if self.directory.exists() and any(
            p.name
            not in {
                "labels.sqlite3",
                "labels.sqlite3-journal",
                "labels.sqlite3-wal",
                "labels.sqlite3-shm",
            }
            for p in self.directory.iterdir()
        ):
            raise LabelError("DEDICATED_DIRECTORY_REQUIRED")
        if self.directory.exists():
            for path in self.directory.iterdir():
                safe_path(path)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / "labels.sqlite3"
        safe_path(self.path)
        if not self.path.exists():
            # Exclusive creation refuses racing initializers; do not open another app's DB.
            with self.path.open("xb"):
                pass
            with self.connect() as con:
                con.executescript("""
                CREATE TABLE events(seq INTEGER PRIMARY KEY, body BLOB NOT NULL, sha256 TEXT NOT NULL);
                CREATE TRIGGER no_event_update BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT,'append only'); END;
                CREATE TRIGGER no_event_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT,'append only'); END;
                PRAGMA user_version=1;
                """)
                raw = encoded({"kind": "init", "context": self.context})
                con.execute("INSERT INTO events VALUES(0,?,?)", (raw, sha(raw)))
        with self.connect() as con:
            self.load(con)

    @contextmanager
    def connect(self):
        safe_path(self.path)
        if self.path.stat().st_size > self.config["max_database_bytes"]:
            raise LabelError("DATABASE_LIMIT")
        con = sqlite3.connect(self.path, timeout=5)
        try:
            con.execute("PRAGMA synchronous=FULL")
            with con:
                yield con
        finally:
            con.close()

    def load(self, con: sqlite3.Connection) -> tuple[dict, list]:
        if settings() != self.config or fixture_context(self.config)[0] != self.context:
            raise LabelError("WORKSPACE_CONTEXT_CHANGED")
        if con.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise LabelError("UNKNOWN_WORKSPACE_SCHEMA")
        if {
            row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type='trigger'")
        } != {"no_event_update", "no_event_delete"}:
            raise LabelError("WORKSPACE_GUARDS_MISSING")
        rows = con.execute(
            "SELECT seq,body,sha256 FROM events ORDER BY seq LIMIT ?",
            (self.config["max_events"] + 1,),
        ).fetchall()
        if not rows or len(rows) > self.config["max_events"]:
            raise LabelError("EVENT_LIMIT_OR_INCOMPLETE_STORE")
        state, events = initial_state(self.context), []
        previous = None
        for index, (seq, raw, digest) in enumerate(rows):
            if (
                seq != index
                or not isinstance(raw, bytes)
                or len(raw) > self.config["max_database_bytes"]
                or sha(raw) != digest
            ):
                raise LabelError("LEDGER_INTEGRITY_FAILURE")
            try:
                value = json.loads(raw)
            except (ValueError, UnicodeError):
                raise LabelError("LEDGER_INTEGRITY_FAILURE") from None
            if encoded(value) != raw:
                raise LabelError("LEDGER_INTEGRITY_FAILURE")
            if not isinstance(value, dict):
                raise LabelError("LEDGER_INTEGRITY_FAILURE")
            if index == 0:
                if value != {"kind": "init", "context": self.context}:
                    raise LabelError("WORKSPACE_CONTEXT_CHANGED")
            else:
                if value.get("previous_sha256") != previous:
                    raise LabelError("LEDGER_INTEGRITY_FAILURE")
                command = value.get("command_id")
                if (
                    not isinstance(command, str)
                    or not re.fullmatch(r"[a-f0-9]{32}", command)
                    or command in state["commands"]
                ):
                    raise LabelError("INVALID_COMMAND_HISTORY")
                apply(state, value, self.config)
                state["commands"][command] = value
            events.append(value)
            previous = digest
        return state, events

    def now(self) -> str:
        at = self.clock()
        if at.tzinfo != timezone.utc:
            raise LabelError("UTC_CLOCK_REQUIRED")
        return at.isoformat()

    def perform(self, kind: str, payload: dict, command_id: str) -> dict:
        if not isinstance(command_id, str) or not re.fullmatch(r"[a-f0-9]{32}", command_id):
            raise LabelError("COMMAND_ID_REQUIRED", 422)
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            state, events = self.load(con)
            previous = state["commands"].get(command_id)
            if previous is not None:
                if kind in ("preview", "reveal") and (
                    previous["phase"] != state["phase"]
                    or payload != {"item_id": item_at(state)}
                    or item_at(state) is None
                ):
                    raise LabelError("CURRENT_ITEM_REQUIRED")
                expected = payload
                if kind == "seal":
                    expected = previous["payload"] if payload == {} else payload
                if previous["kind"] != kind or previous["payload"] != expected:
                    raise LabelError("COMMAND_ID_CONFLICT")
                return self.view(state)
            if len(events) >= self.config["max_events"]:
                raise LabelError("EVENT_LIMIT")
            at = self.now()
            if kind == "seal":
                if (
                    payload != {}
                    or state["phase"] not in ("pass1", "pass2", "adjudication")
                    or item_at(state) is not None
                ):
                    raise LabelError("PASS_INCOMPLETE")
                payload = seal_value(
                    state, "final" if state["phase"] == "adjudication" else state["phase"], at
                )
            event = {
                "kind": kind,
                "at": at,
                "payload": payload,
                "command_id": command_id,
                "previous_sha256": sha(encoded(events[-1])),
                "phase": state["phase"],
            }
            apply(state, event, self.config)
            raw = encoded(event)
            con.execute("INSERT INTO events VALUES(?,?,?)", (len(events), raw, sha(raw)))
            return self.view(state)

    def view(self, state: dict) -> dict:
        current, phase = item_at(state), state["phase"]
        now = utc(self.now())
        if state["last_at"] and now < utc(state["last_at"]):
            raise LabelError("CLOCK_MOVED_BACKWARDS")
        ready_at = None
        if "pass1" in state["seals"]:
            ready_at = utc(state["seals"]["pass1"]["manifest"]["sealed_at"]) + timedelta(
                days=self.config["minimum_gap_days"]
            )
        completed = (
            len(state["records"][phase])
            if phase in ("pass1", "pass2")
            else len(state["records"]["pass1"])
            if phase == "waiting"
            else len(state["final_records"])
            if phase in ("adjudication", "complete")
            else 0
        )
        result = {
            "mode": "fixture_practice_only",
            "phase": phase,
            "item_id": current,
            "total": len(self.media),
            "item_ids": sorted(self.media),
            "completed": completed,
            "server_time": now.isoformat(),
            "can_start": phase == "ready" or (phase == "waiting" and now >= ready_at),
            "pass2_ready_at": ready_at.isoformat() if ready_at else None,
            "can_seal": phase in ("pass1", "pass2", "adjudication") and current is None,
            "invalid_current": is_invalid(state, current) if current else False,
            "study_authorized": False,
        }
        if phase == "adjudication" and current:
            result["human_passes"] = [state["records"][p][current] for p in ("pass1", "pass2")]
        return result

    def status(self) -> dict:
        with self.connect() as con:
            state, _ = self.load(con)
            return self.view(state)

    def render(self, identifier: str, *, reveal: bool, command_id: str) -> bytes:
        self.perform("reveal" if reveal else "preview", {"item_id": identifier}, command_id)
        with Image.open(io.BytesIO(self.media[identifier]), formats=["PPM"]) as image:
            image = image.convert("RGB")
            if not reveal:
                image.thumbnail((self.config["preview_edge"], self.config["preview_edge"]))
                image = image.filter(ImageFilter.GaussianBlur(self.config["preview_blur_radius"]))
                image = Image.blend(image, Image.new("RGB", image.size, (128, 128, 128)), 0.9)
            output = io.BytesIO()
            image.save(output, format="PNG")
            return output.getvalue()

    def export(self) -> dict:
        with self.connect() as con:
            state, events = self.load(con)
            self.view(state)
            if state["phase"] != "complete":
                raise LabelError("FINAL_SEAL_REQUIRED", 403)
            effective = []
            for identifier, original in state["final_records"].items():
                record = dict(original)
                if is_invalid(state, identifier):
                    record.update(
                        label=None,
                        policy_rule=[],
                        validity_status="pending_unexposed_remediation",
                        adjudication_status="unresolved",
                    )
                effective.append(record)
            return {
                "scope": "fixture practice export; not study labels or independent evidence",
                "study_authorized": False,
                "fixed_denominator": len(self.media),
                "context": self.context,
                "seals": state["seals"],
                "effective_records": effective,
                "events": events,
                "ledger_head_sha256": sha(encoded(events[-1])),
                "model_version": "not_used",
                "ml_result_state": "Untested",
                "ml_wording": "No suitable confirmatory evaluation was run.",
            }
