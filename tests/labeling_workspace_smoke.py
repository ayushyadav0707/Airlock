"""Actual CLI/HTTP/restart smoke with color fixtures and the real server clock."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path

import httpx

from airlock.labeling import LabelStore
from scripts.validation_prep import ROOT


@contextmanager
def server(directory: Path):
    command = [
        sys.executable,
        "-m",
        "airlock",
        "label-demo",
        "--workspace",
        str(directory),
        "--no-browser",
    ]
    process = subprocess.Popen(
        command,
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf8",
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    lines = queue.Queue()

    def read():
        for line in process.stdout:
            lines.put(line)
        lines.put(None)

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    try:
        for _ in range(16):
            line = lines.get(timeout=20)
            if line is None:
                raise RuntimeError("CLI stopped before readiness")
            if line.startswith("Score-free fixture practice ready: "):
                yield line.split(": ", 1)[1].strip()
                break
        else:
            raise RuntimeError("CLI readiness message missing")
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
        thread.join(timeout=2)
        process.stdout.close()


@contextmanager
def client(url: str):
    with httpx.Client(base_url=url, trust_env=False, timeout=10) as result:
        response = result.post("/session", json={}, headers={"X-Label-Bootstrap": "1"})
        response.raise_for_status()
        result.headers["X-Label-CSRF"] = response.json()["csrf"]
        yield result


def smoke() -> dict:
    directory = ROOT / "storage" / ("labeling-http-smoke-" + uuid.uuid4().hex)
    with server(directory) as url, client(url) as http:
        assert http.get("/").status_code == 200
        for asset in ("label.js", "label.css"):
            assert http.get("/" + asset).status_code == 200

        def action(kind, payload=None, key=None):
            return http.post(
                "/api/action/" + kind,
                json={"command_id": key or uuid.uuid4().hex, "payload": payload or {}},
            )

        assert http.get("/api/export").status_code == 403
        response = action("start")
        response.raise_for_status()
        state = response.json()
        while state["item_id"]:
            identifier = state["item_id"]
            assert action("preview", {"item_id": identifier}).headers["content-type"] == "image/png"
            assert action("reveal", {"item_id": identifier}).headers["content-type"] == "image/png"
            key = uuid.uuid4().hex
            payload = {
                "item_id": identifier,
                "label": "ALLOW",
                "policy_rule": ["4"],
                "ambiguous": False,
                "skipped": False,
                "viewing_complete": True,
            }
            response = action("record", payload, key)
            response.raise_for_status()
            state = response.json()
            retry = action("record", payload, key)
            retry.raise_for_status()
            assert {k: v for k, v in retry.json().items() if k != "server_time"} == {
                k: v for k, v in state.items() if k != "server_time"
            }
        sealed = action("seal")
        sealed.raise_for_status()
        assert sealed.json()["phase"] == "waiting"
        assert action("start").status_code == 409
        assert http.get("/api/export").status_code == 403
    # A new process/session resumes the committed state with no time bypass.
    with server(directory) as url, client(url) as http:
        state = http.get("/api/state").json()
        assert state["phase"] == "waiting" and state["can_start"] is False
        assert "human_passes" not in state and "records" not in state
    store = LabelStore(directory)
    with store.connect() as con:
        private, _ = store.load(con)
        seal_sha256 = private["seals"]["pass1"]["seal_sha256"]
    return {
        "cli_http": "PASS",
        "workspace": str(directory.relative_to(ROOT)),
        "first_pass_responses": state["completed"],
        "pass1_seal_sha256": seal_sha256,
        "restart_recovered": True,
        "actual_clock_early_pass2_refused": True,
        "early_export_refused": True,
        "model_calls": 0,
        "study_authorized": False,
        "actual_browser_run": False,
        "real_fourteen_day_gap_elapsed": False,
    }


if __name__ == "__main__":
    print(json.dumps(smoke(), indent=2))
